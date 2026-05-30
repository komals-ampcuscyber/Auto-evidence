"""Provider-specific evaluators that derive pass/fail/partial/no_evidence from raw payloads."""

from app.db.models import (
    CollectionStatus,
    ConfidenceLevel,
    EvidenceRaw,
    NormalizedResult,
    SeverityLevel,
)
from app.pipeline.normalization.rules import default_mapping
from app.pipeline.normalization.types import GraceNormalizedItem
from app.storage.envelope import is_failed_payload


def _item(
    raw: EvidenceRaw,
    *,
    resource_id: str,
    result: NormalizedResult,
    confidence: ConfidenceLevel,
    severity: SeverityLevel = SeverityLevel.INFO,
    control_key: str | None = None,
    evidence_type: str | None = None,
    resource_type: str | None = None,
) -> GraceNormalizedItem:
    ck, et, rt = default_mapping(raw.evidence_type)
    return GraceNormalizedItem(
        control_key=control_key or ck,
        evidence_type=evidence_type or et,
        resource_type=resource_type or rt,
        resource_id=resource_id,
        result=result,
        confidence=confidence,
        severity=severity,
    )


def _failed_collection(raw: EvidenceRaw) -> list[GraceNormalizedItem]:
    ck, et, rt = default_mapping(raw.evidence_type)
    if raw.collection_status == CollectionStatus.PERMISSION_GAP:
        confidence = ConfidenceLevel.LOW
    else:
        confidence = ConfidenceLevel.LOW
    return [
        GraceNormalizedItem(
            control_key=ck,
            evidence_type=et,
            resource_type=rt,
            resource_id=raw.resource_id,
            result=NormalizedResult.NO_EVIDENCE,
            confidence=confidence,
            severity=SeverityLevel.MEDIUM,
        )
    ]


def evaluate_aws_s3_bucket(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    items: list[GraceNormalizedItem] = []
    if payload.get("public_access_block") or payload.get("PublicAccessBlockConfiguration"):
        items.extend(evaluate_aws_s3_public_access(raw, payload))

    encryption = payload.get("encryption") or {}
    rules = encryption.get("Rules") or encryption.get("ServerSideEncryptionConfiguration", {}).get(
        "Rules", []
    )
    if rules:
        algo = rules[0].get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm", "")
        kms = algo == "aws:kms"
        items.append(
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.PASS if kms else NormalizedResult.PARTIAL,
                confidence=ConfidenceLevel.HIGH,
                severity=SeverityLevel.INFO if kms else SeverityLevel.LOW,
            )
        )
        return items
    items.append(
        _item(
            raw,
            resource_id=raw.resource_id,
            result=NormalizedResult.FAIL,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.HIGH,
        )
    )
    return items


def evaluate_aws_s3_public_access(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    pab = payload.get("public_access_block") or payload.get("PublicAccessBlockConfiguration") or {}
    blocked = all(
        pab.get(k, False)
        for k in (
            "BlockPublicAcls",
            "BlockPublicPolicy",
            "IgnorePublicAcls",
            "RestrictPublicBuckets",
        )
    )
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            control_key="data_access_control",
            evidence_type="s3_public_access_block",
            resource_type="s3_bucket",
            result=NormalizedResult.PASS if blocked else NormalizedResult.FAIL,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.INFO if blocked else SeverityLevel.HIGH,
        )
    ]


def evaluate_aws_password_policy(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    policy = payload.get("policy") or payload
    compliant = bool(policy.get("MinimumPasswordLength", 0) >= 12)
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=NormalizedResult.PASS if compliant else NormalizedResult.FAIL,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.INFO if compliant else SeverityLevel.MEDIUM,
        )
    ]


def evaluate_aws_cloudtrail(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    trail = payload.get("trail") or payload
    status = payload.get("status") or {}
    is_logging = status.get("IsLogging", False)
    is_multi_region = trail.get("IsMultiRegionTrail", False)
    if is_logging and is_multi_region:
        result = NormalizedResult.PASS
    elif is_logging:
        result = NormalizedResult.PARTIAL
    else:
        result = NormalizedResult.FAIL
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=result,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.INFO if result == NormalizedResult.PASS else SeverityLevel.MEDIUM,
        )
    ]


def evaluate_github_branch_protection(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    protected = payload.get("protected", payload.get("required_reviews", False))
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=NormalizedResult.PASS if protected else NormalizedResult.FAIL,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.INFO if protected else SeverityLevel.MEDIUM,
        )
    ]


def evaluate_gcp_storage_bucket(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    if not payload:
        payload = {}
    encryption = payload.get("encryption") or payload.get("default_kms_key") or {}
    if not isinstance(encryption, dict):
        encryption = {}
    has_cmek = bool(payload.get("default_kms_key") or encryption.get("defaultKmsKeyName"))
    has_encryption = has_cmek or encryption.get("defaultKmsKeyName")
    if has_cmek:
        result = NormalizedResult.PASS
    elif has_encryption:
        result = NormalizedResult.PARTIAL
    else:
        default_enc = encryption.get("defaultEncryption") or {}
        result = (
            NormalizedResult.PARTIAL
            if default_enc
            else NormalizedResult.FAIL
        )
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=result,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.INFO,
        )
    ]


def evaluate_workspace_2sv(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    items: list[GraceNormalizedItem] = []
    for user in payload.get("users", []):
        email = user.get("primaryEmail") or user.get("id") or "unknown"
        enrolled = user.get("isEnrolledIn2Sv", False)
        enforced = user.get("isEnforcedIn2Sv", False)
        if enforced:
            result = NormalizedResult.PASS
        elif enrolled:
            result = NormalizedResult.PARTIAL
        else:
            result = NormalizedResult.FAIL
        items.append(
            _item(
                raw,
                resource_id=email,
                result=result,
                confidence=ConfidenceLevel.HIGH,
                severity=SeverityLevel.INFO if result == NormalizedResult.PASS else SeverityLevel.MEDIUM,
            )
        )
    if not items:
        total = payload.get("count", 0)
        if total == 0:
            return [_item(raw, resource_id=raw.resource_id, result=NormalizedResult.NO_EVIDENCE, confidence=ConfidenceLevel.MEDIUM)]
        enrolled_count = payload.get("enrolled_count", 0)
        enforced_count = payload.get("enforced_count", 0)
        count = payload.get("count", 1)
        if enforced_count == count:
            result = NormalizedResult.PASS
        elif enrolled_count == count:
            result = NormalizedResult.PARTIAL
        elif enrolled_count > 0:
            result = NormalizedResult.PARTIAL
        else:
            result = NormalizedResult.FAIL
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=result,
                confidence=ConfidenceLevel.MEDIUM,
            )
        ]
    return items


def evaluate_drive_public_sharing(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    files = payload.get("files", [])
    if not files:
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.PASS,
                confidence=ConfidenceLevel.MEDIUM,
                severity=SeverityLevel.INFO,
            )
        ]
    items = []
    for file_obj in files:
        fid = file_obj.get("file_id") or file_obj.get("name") or "unknown"
        discoverable = file_obj.get("allow_file_discovery", False)
        items.append(
            _item(
                raw,
                resource_id=fid,
                result=NormalizedResult.FAIL,
                confidence=ConfidenceLevel.HIGH,
                severity=SeverityLevel.CRITICAL if discoverable else SeverityLevel.HIGH,
            )
        )
    return items


def evaluate_security_findings(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    findings = (
        payload.get("findings")
        or payload.get("Findings")
        or payload.get("activities")
        or payload.get("items")
        or []
    )
    count = payload.get("count", len(findings))
    if count == 0:
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.PASS,
                confidence=ConfidenceLevel.MEDIUM,
            )
        ]
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=NormalizedResult.FAIL,
            confidence=ConfidenceLevel.HIGH,
            severity=SeverityLevel.HIGH,
        )
    ]


def evaluate_informational(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    if payload.get("error") or payload.get("error_type"):
        return _failed_collection(raw)
    has_data = any(
        payload.get(k)
        for k in ("users", "groups", "files", "buckets", "activities", "items", "count")
    )
    result = NormalizedResult.NO_EVIDENCE if not has_data else NormalizedResult.PARTIAL
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=result,
            confidence=ConfidenceLevel.MEDIUM,
        )
    ]


def evaluate_gcp_iam_policy(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    """Evaluate GCP IAM policy for privileged access and MFA-related constraints."""
    bindings = payload.get("bindings") or payload.get("policy", {}).get("bindings") or []
    admin_roles = ("roles/owner", "roles/editor", "roles/iam.securityAdmin", "roles/resourcemanager.projectIamAdmin")
    risky = [
        b for b in bindings
        if any(role in str(b.get("role", "")) for role in admin_roles)
    ]
    mfa_signals = (
        "mfa",
        "2sv",
        "2-step",
        "multifactor",
        "constraints/iam.allowServiceAccountCredentialLifetimeShortening",
    )
    policy_text = str(payload).lower()
    has_mfa_constraint = any(sig in policy_text for sig in mfa_signals)

    if has_mfa_constraint:
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.PASS,
                confidence=ConfidenceLevel.MEDIUM,
                evidence_type="iam_mfa_policy",
                control_key="mfa_enforcement",
            )
        ]
    if risky:
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.PARTIAL,
                confidence=ConfidenceLevel.MEDIUM,
                severity=SeverityLevel.MEDIUM,
                evidence_type="iam_policy_binding",
            )
        ]
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=NormalizedResult.PASS,
            confidence=ConfidenceLevel.MEDIUM,
            evidence_type="iam_policy_binding",
        )
    ]


def evaluate_aws_iam_user(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    """Evaluate IAM user MFA posture from embedded mfa_devices in user payload."""
    mfa_devices = payload.get("mfa_devices") or []
    user = payload.get("user") or {}
    username = user.get("UserName") or raw.resource_id
    attached = payload.get("attached_policies") or []
    inline = payload.get("inline_policies") or {}
    is_privileged = bool(attached) or bool(inline)
    has_mfa = len(mfa_devices) > 0

    if has_mfa:
        result = NormalizedResult.PASS
    elif is_privileged:
        result = NormalizedResult.FAIL
    else:
        result = NormalizedResult.PARTIAL

    return [
        _item(
            raw,
            resource_id=username,
            result=result,
            confidence=ConfidenceLevel.HIGH,
            control_key="mfa_enforcement",
            evidence_type="iam_mfa_device",
            resource_type="iam_user",
            severity=SeverityLevel.INFO if has_mfa else SeverityLevel.MEDIUM,
        )
    ]


def evaluate_github_organization_mfa(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    tfa_required = payload.get("two_factor_requirement_enabled", False)
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=NormalizedResult.PASS if tfa_required else NormalizedResult.FAIL,
            confidence=ConfidenceLevel.HIGH,
            control_key="mfa_enforcement",
            evidence_type="github_org_mfa",
            resource_type="github_organization",
            severity=SeverityLevel.INFO if tfa_required else SeverityLevel.MEDIUM,
        )
    ]


def evaluate_azure_entra_mfa(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    if payload.get("error") or payload.get("status_code"):
        return _failed_collection(raw)
    users = payload.get("value") or []
    if not users:
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.NO_EVIDENCE,
                confidence=ConfidenceLevel.MEDIUM,
                control_key="mfa_enforcement",
                evidence_type="entra_mfa_registration",
            )
        ]
    registered = sum(
        1
        for user in users
        if user.get("isMfaRegistered") or user.get("isMfaCapable") or user.get("isAdmin")
    )
    total = len(users)
    if registered == total:
        result = NormalizedResult.PASS
    elif registered > 0:
        result = NormalizedResult.PARTIAL
    else:
        result = NormalizedResult.FAIL
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=result,
            confidence=ConfidenceLevel.HIGH,
            control_key="mfa_enforcement",
            evidence_type="entra_mfa_registration",
            resource_type="tenant",
            severity=SeverityLevel.INFO if result == NormalizedResult.PASS else SeverityLevel.MEDIUM,
        )
    ]


def evaluate_data_classification_posture(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    if payload.get("enabled") is False or payload.get("error"):
        return [
            _item(
                raw,
                resource_id=raw.resource_id,
                result=NormalizedResult.NO_EVIDENCE,
                confidence=ConfidenceLevel.MEDIUM,
                control_key="data_classification",
                evidence_type="data_classification",
                resource_type=raw.evidence_type.split(".")[-1] if raw.evidence_type else "resource",
            )
        ]

    count = (
        payload.get("job_count")
        or payload.get("account_count")
        or payload.get("template_count")
        or payload.get("trigger_count")
        or 0
    )
    if isinstance(count, dict):
        count = 0
    result = NormalizedResult.PASS if count else NormalizedResult.PARTIAL
    return [
        _item(
            raw,
            resource_id=raw.resource_id,
            result=result,
            confidence=ConfidenceLevel.HIGH if count else ConfidenceLevel.MEDIUM,
            control_key="data_classification",
            evidence_type="data_classification",
            resource_type=raw.evidence_type.split(".")[-1] if raw.evidence_type else "resource",
            severity=SeverityLevel.INFO if count else SeverityLevel.LOW,
        )
    ]


EVALUATORS = {
    "aws.s3.bucket": evaluate_aws_s3_bucket,
    "aws.iam.user": evaluate_aws_iam_user,
    "aws.iam.password_policy": evaluate_aws_password_policy,
    "aws.cloudtrail.trail": evaluate_aws_cloudtrail,
    "github.branch_protection": evaluate_github_branch_protection,
    "github.organization": evaluate_github_organization_mfa,
    "azure.entra.mfa_registration": evaluate_azure_entra_mfa,
    "gcp.storage.bucket": evaluate_gcp_storage_bucket,
    "gcp.iam.policy": evaluate_gcp_iam_policy,
    "google_workspace.two_step_verification": evaluate_workspace_2sv,
    "google_drive.public_sharing": evaluate_drive_public_sharing,
    "aws.guardduty.findings": evaluate_security_findings,
    "aws.securityhub.findings": evaluate_security_findings,
    "gcp.security.finding": evaluate_security_findings,
    "azure.defender.assessments": evaluate_security_findings,
    "aws.macie.session": evaluate_data_classification_posture,
    "aws.macie.classification_jobs": evaluate_data_classification_posture,
    "aws.macie.sensitive_data_jobs": evaluate_data_classification_posture,
    "azure.purview.account": evaluate_data_classification_posture,
    "gcp.dlp.inspect_templates": evaluate_data_classification_posture,
    "gcp.dlp.job_triggers": evaluate_data_classification_posture,
}


def evaluate_raw(raw: EvidenceRaw, payload: dict) -> list[GraceNormalizedItem]:
    if raw.collection_status in (CollectionStatus.FAILED, CollectionStatus.PERMISSION_GAP):
        return _failed_collection(raw)
    if raw.evidence_type.endswith("_error") or raw.evidence_type.endswith("_status"):
        if is_failed_payload(payload):
            return _failed_collection(raw)

    evaluator = EVALUATORS.get(raw.evidence_type)
    if evaluator:
        return evaluator(raw, payload)

    return evaluate_informational(raw, payload)
