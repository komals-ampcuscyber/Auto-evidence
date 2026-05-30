"""AWS read-only evidence fetchers."""

from datetime import datetime, timedelta
from typing import Any, Callable

from botocore.exceptions import ClientError

from app.connectors.base import RawFetchResult, make_raw_result

# API error codes that indicate a service is disabled or unavailable in the region
_SERVICE_UNAVAILABLE = {
    "AccessDeniedException",
    "AccessDenied",
    "SubscriptionRequiredException",
    "InvalidAccessException",
    "AWSOrganizationsNotInUseException",
    "OptInRequired",
}


def _client_error_payload(exc: ClientError) -> dict:
    return {"error": exc.response.get("Error", {}), "error_code": exc.response.get("Error", {}).get("Code")}


from app.connectors.fetch_errors import aws_safe_fetch


def _safe_fetch(label: str, fn: Callable[[], list[RawFetchResult]]) -> list[RawFetchResult]:
    return aws_safe_fetch(label, fn)


def fetch_iam(session, now: datetime) -> list[RawFetchResult]:
    iam = session.client("iam")
    records: list[RawFetchResult] = []

    for user in _paginate(iam, "list_users", "Users"):
        username = user["UserName"]
        attached = iam.list_attached_user_policies(UserName=username).get("AttachedPolicies", [])
        inline_names = iam.list_user_policies(UserName=username).get("PolicyNames", [])
        inline_policies = {}
        for name in inline_names:
            inline_policies[name] = iam.get_user_policy(UserName=username, PolicyName=name)

        mfa_devices = iam.list_mfa_devices(UserName=username).get("MFADevices", [])
        records.append(
            make_raw_result(
                api_source="aws.iam.list_users",
                resource_type="aws.iam.user",
                resource_id=username,
                raw_response={
                    "user": user,
                    "attached_policies": attached,
                    "inline_policies": inline_policies,
                    "mfa_devices": mfa_devices,
                },
                fetched_at=now,
            )
        )

    for role in _paginate(iam, "list_roles", "Roles"):
        role_name = role["RoleName"]
        attached = iam.list_attached_role_policies(RoleName=role_name).get("AttachedPolicies", [])
        inline_names = iam.list_role_policies(RoleName=role_name).get("PolicyNames", [])
        inline_policies = {}
        for name in inline_names:
            inline_policies[name] = iam.get_role_policy(RoleName=role_name, PolicyName=name)
        records.append(
            make_raw_result(
                api_source="aws.iam.list_roles",
                resource_type="aws.iam.role",
                resource_id=role_name,
                raw_response={
                    "role": role,
                    "attached_policies": attached,
                    "inline_policies": inline_policies,
                },
                fetched_at=now,
            )
        )

    virtual_mfa = iam.list_virtual_mfa_devices().get("VirtualMFADevices", [])
    records.append(
        make_raw_result(
            api_source="aws.iam.list_virtual_mfa_devices",
            resource_type="aws.iam.mfa_devices",
            resource_id="account",
            raw_response={"virtual_mfa_devices": virtual_mfa},
            fetched_at=now,
        )
    )

    for policy in _paginate(iam, "list_policies", "Policies", Scope="Local"):
        policy_arn = policy["Arn"]
        version = iam.get_policy(PolicyArn=policy_arn).get("Policy", {})
        default_version = version.get("DefaultVersionId")
        document = None
        if default_version:
            document = iam.get_policy_version(PolicyArn=policy_arn, VersionId=default_version)
        records.append(
            make_raw_result(
                api_source="aws.iam.list_policies",
                resource_type="aws.iam.policy",
                resource_id=policy_arn,
                raw_response={"policy": policy, "version": version, "document": document},
                fetched_at=now,
            )
        )

    for policy in _paginate(iam, "list_policies", "Policies", Scope="AWS", OnlyAttached=True):
            policy_arn = policy["Arn"]
            version = iam.get_policy(PolicyArn=policy_arn).get("Policy", {})
            default_version = version.get("DefaultVersionId")
            document = None
            if default_version:
                document = iam.get_policy_version(PolicyArn=policy_arn, VersionId=default_version)
            records.append(
                make_raw_result(
                    api_source="aws.iam.list_policies",
                    resource_type="aws.iam.policy",
                    resource_id=policy_arn,
                    raw_response={"policy": policy, "version": version, "document": document},
                    fetched_at=now,
                )
            )

    try:
        pwd_policy = iam.get_account_password_policy().get("PasswordPolicy", {})
        records.append(
            make_raw_result(
                api_source="aws.iam.get_account_password_policy",
                resource_type="aws.iam.password_policy",
                resource_id="account",
                raw_response=pwd_policy,
                fetched_at=now,
            )
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "NoSuchEntity":
            raise

    return records


def fetch_s3(session, now: datetime) -> list[RawFetchResult]:
    s3 = session.client("s3")
    records: list[RawFetchResult] = []
    buckets = s3.list_buckets().get("Buckets", [])

    records.append(
        make_raw_result(
            api_source="aws.s3.list_buckets",
            resource_type="aws.s3.bucket_list",
            resource_id="account",
            raw_response={"buckets": buckets, "count": len(buckets)},
            fetched_at=now,
        )
    )

    for bucket in buckets:
        name = bucket["Name"]
        bucket_location = _optional_call(s3.get_bucket_location, Bucket=name)
        public_block = _optional_call(s3.get_public_access_block, Bucket=name)
        encryption = _optional_call(s3.get_bucket_encryption, Bucket=name)
        records.append(
            make_raw_result(
                api_source="aws.s3.get_bucket_configuration",
                resource_type="aws.s3.bucket",
                resource_id=name,
                raw_response={
                    "bucket": bucket,
                    "location": bucket_location,
                    "public_access_block": public_block,
                    "encryption": encryption,
                },
                fetched_at=now,
            )
        )
    return records


def fetch_cloudtrail(session, now: datetime) -> list[RawFetchResult]:
    ct = session.client("cloudtrail")
    records: list[RawFetchResult] = []
    trails = ct.describe_trails(includeShadowTrails=True).get("trailList", [])

    for trail in trails:
        name = trail["Name"]
        arn = trail.get("TrailARN", name)
        status = ct.get_trail_status(Name=arn if trail.get("TrailARN") else name)
        event_selectors = _optional_call(ct.get_event_selectors, TrailName=name)
        records.append(
            make_raw_result(
                api_source="aws.cloudtrail.describe_trails",
                resource_type="aws.cloudtrail.trail",
                resource_id=name,
                raw_response={"trail": trail, "status": status, "event_selectors": event_selectors},
                fetched_at=now,
            )
        )
    return records


def fetch_config(session, now: datetime) -> list[RawFetchResult]:
    config_client = session.client("config")
    records: list[RawFetchResult] = []

    recorders = config_client.describe_configuration_recorders().get("ConfigurationRecorders", [])
    recorder_status = config_client.describe_configuration_recorder_status().get(
        "ConfigurationRecordersStatus", []
    )
    delivery_channels = config_client.describe_delivery_channels().get("DeliveryChannels", [])

    records.append(
        make_raw_result(
            api_source="aws.config.describe_configuration_recorders",
            resource_type="aws.config.recorder",
            resource_id="account",
            raw_response={
                "recorders": recorders,
                "recorder_status": recorder_status,
                "delivery_channels": delivery_channels,
            },
            fetched_at=now,
        )
    )

    for rule in _paginate(config_client, "describe_config_rules", "ConfigRules"):
        name = rule["ConfigRuleName"]
        compliance = config_client.describe_compliance_by_config_rule(ConfigRuleNames=[name])
        records.append(
            make_raw_result(
                api_source="aws.config.describe_config_rules",
                resource_type="aws.config.rule",
                resource_id=name,
                raw_response={"rule": rule, "compliance": compliance.get("ComplianceByConfigRules", [])},
                fetched_at=now,
            )
        )
    return records


def fetch_kms(session, now: datetime) -> list[RawFetchResult]:
    kms = session.client("kms")
    records: list[RawFetchResult] = []

    key_ids: list[str] = []
    paginator = kms.get_paginator("list_keys")
    for page in paginator.paginate():
        for key in page.get("Keys", []):
            key_ids.append(key["KeyId"])

    for key_id in key_ids:
        metadata = kms.describe_key(KeyId=key_id).get("KeyMetadata", {})
        rotation = _optional_call(kms.get_key_rotation_status, KeyId=key_id)
        policy = _optional_call(kms.get_key_policy, KeyId=key_id, PolicyName="default")
        records.append(
            make_raw_result(
                api_source="aws.kms.describe_key",
                resource_type="aws.kms.key",
                resource_id=key_id,
                raw_response={"metadata": metadata, "rotation_status": rotation, "policy": policy},
                fetched_at=now,
            )
        )
    return records


def fetch_backup(session, now: datetime) -> list[RawFetchResult]:
    backup = session.client("backup")
    records: list[RawFetchResult] = []

    plans = backup.list_backup_plans().get("BackupPlansList", [])
    for plan in plans:
        plan_id = plan["BackupPlanId"]
        detail = backup.get_backup_plan(BackupPlanId=plan_id)
        selections = backup.list_backup_selections(BackupPlanId=plan_id).get("BackupSelectionsList", [])
        records.append(
            make_raw_result(
                api_source="aws.backup.list_backup_plans",
                resource_type="aws.backup.plan",
                resource_id=plan_id,
                raw_response={"plan_summary": plan, "plan": detail, "selections": selections},
                fetched_at=now,
            )
        )

    vaults = backup.list_backup_vaults().get("BackupVaultList", [])
    records.append(
        make_raw_result(
            api_source="aws.backup.list_backup_vaults",
            resource_type="aws.backup.vaults",
            resource_id="account",
            raw_response={"vaults": vaults},
            fetched_at=now,
        )
    )
    return records


def fetch_guardduty(session, now: datetime) -> list[RawFetchResult]:
    gd = session.client("guardduty")
    records: list[RawFetchResult] = []
    detectors = gd.list_detectors().get("DetectorIds", [])

    if not detectors:
        return [
            make_raw_result(
                api_source="aws.guardduty.list_detectors",
                resource_type="aws.guardduty.status",
                resource_id="account",
                raw_response={"enabled": False, "detector_ids": []},
                fetched_at=now,
            )
        ]

    since = int((now - timedelta(days=30)).timestamp() * 1000)
    for detector_id in detectors:
        detector = gd.get_detector(DetectorId=detector_id)
        findings = gd.list_findings(
            DetectorId=detector_id,
            FindingCriteria={"Criterion": {"updatedAt": {"Gte": since}}},
        ).get("FindingIds", [])
        finding_details = []
        if findings:
            finding_details = gd.get_findings(DetectorId=detector_id, FindingIds=findings[:50]).get("Findings", [])
        records.append(
            make_raw_result(
                api_source="aws.guardduty.list_findings",
                resource_type="aws.guardduty.findings",
                resource_id=detector_id,
                raw_response={
                    "detector": detector,
                    "finding_count": len(findings),
                    "findings": finding_details,
                },
                fetched_at=now,
            )
        )
    return records


def fetch_security_hub(session, now: datetime) -> list[RawFetchResult]:
    sh = session.client("securityhub")
    records: list[RawFetchResult] = []

    try:
        enabled = sh.get_enabled_standards().get("Standards", [])
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in _SERVICE_UNAVAILABLE or "not subscribed" in str(exc).lower():
            return [
                make_raw_result(
                    api_source="aws.securityhub.get_enabled_standards",
                    resource_type="aws.securityhub.status",
                    resource_id="account",
                    raw_response={"enabled": False, "error": _client_error_payload(exc)},
                    fetched_at=now,
                )
            ]
        raise

    findings_resp = sh.get_findings(
        Filters={"UpdatedAt": [{"DateRange": {"Value": 30, "Unit": "DAYS"}}]},
        MaxResults=100,
    )
    records.append(
        make_raw_result(
            api_source="aws.securityhub.get_findings",
            resource_type="aws.securityhub.findings",
            resource_id="account",
            raw_response={
                "enabled_standards": enabled,
                "findings": findings_resp.get("Findings", []),
                "finding_count": len(findings_resp.get("Findings", [])),
            },
            fetched_at=now,
        )
    )
    return records


def fetch_ec2_security_groups(session, now: datetime) -> list[RawFetchResult]:
    ec2 = session.client("ec2")
    records: list[RawFetchResult] = []

    for sg in _paginate(ec2, "describe_security_groups", "SecurityGroups"):
        sg_id = sg["GroupId"]
        records.append(
            make_raw_result(
                api_source="aws.ec2.describe_security_groups",
                resource_type="aws.ec2.security_group",
                resource_id=sg_id,
                raw_response={"security_group": sg},
                fetched_at=now,
            )
        )
    return records


def fetch_macie(session, now: datetime) -> list[RawFetchResult]:
    macie = session.client("macie2")
    records: list[RawFetchResult] = []

    try:
        session_info = macie.get_macie_session()
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in _SERVICE_UNAVAILABLE:
            return [
                make_raw_result(
                    api_source="aws.macie2.get_macie_session",
                    resource_type="aws.macie.status",
                    resource_id="account",
                    raw_response={"enabled": False, "error": _client_error_payload(exc)},
                    fetched_at=now,
                )
            ]
        raise

    records.append(
        make_raw_result(
            api_source="aws.macie2.get_macie_session",
            resource_type="aws.macie.session",
            resource_id="account",
            raw_response=session_info,
            fetched_at=now,
        )
    )

    jobs_resp = macie.list_classification_jobs(maxResults=100)
    jobs = jobs_resp.get("items", [])
    records.append(
        make_raw_result(
            api_source="aws.macie2.list_classification_jobs",
            resource_type="aws.macie.classification_jobs",
            resource_id="account",
            raw_response={"jobs": jobs, "job_count": len(jobs)},
            fetched_at=now,
        )
    )

    try:
        templates = _paginate(macie, "list_sensitive_data_discovery_jobs", "items")
    except ClientError:
        templates = []
    records.append(
        make_raw_result(
            api_source="aws.macie2.list_sensitive_data_discovery_jobs",
            resource_type="aws.macie.sensitive_data_jobs",
            resource_id="account",
            raw_response={"jobs": templates, "job_count": len(templates)},
            fetched_at=now,
        )
    )
    return records


def _paginate(client, method_name: str, result_key: str, **kwargs) -> list[dict]:
    method = getattr(client, method_name)
    paginator = client.get_paginator(method_name)
    items: list[dict] = []
    for page in paginator.paginate(**kwargs):
        items.extend(page.get(result_key, []))
    return items


def _optional_call(fn: Callable, *args, **kwargs) -> Any:
    try:
        return fn(*args, **kwargs)
    except ClientError as exc:
        return _client_error_payload(exc)
