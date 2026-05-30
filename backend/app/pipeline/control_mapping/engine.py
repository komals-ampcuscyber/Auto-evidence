"""Map normalized evidence to SCF compliance controls using rule catalog."""

from sqlalchemy.orm import Session

from app.db.models import (
    ComplianceControl,
    ControlEvidenceMapping,
    ControlMapping,
    EvidenceNormalized,
    NormalizedEvidence,
    NormalizedResult,
)
from app.pipeline.control_mapping.canonical import resolve_canonical_evidence_type
from app.pipeline.control_mapping.seed import SCF_FRAMEWORK


class ControlMappingEngine:
    """
    Map normalized evidence to SCF controls via control_evidence_mapping rules.

    SCF is the source-of-truth control library. ISO 27001, SOC 2, PCI DSS,
    HIPAA, and NIST are reporting views (see framework_control_views).
    """

    def __init__(self, db: Session):
        self.db = db

    def map_normalized(
        self,
        evidence: EvidenceNormalized,
        target_controls: list[str] | None = None,
    ) -> list[ControlMapping]:
        canonical_type = resolve_canonical_evidence_type(
            evidence.evidence_type,
            evidence.control_key,
        )
        rules = self._matching_rules(canonical_type, evidence.provider)
        mappings: list[ControlMapping] = []

        for rule in rules:
            control = self._get_scf_control(rule.control_id)
            if self._already_mapped(evidence.normalized_id, rule.mapping_id):
                continue
            mapping = ControlMapping(
                evidence_normalized_id=evidence.normalized_id,
                control_id=control.id,
                rule_mapping_id=rule.mapping_id,
                mapping_rule=rule.evaluation_rule,
                confidence=_confidence_score(evidence.confidence),
            )
            self.db.add(mapping)
            mappings.append(mapping)

        for scf_control_id in target_controls or []:
            if any(r.control_id == scf_control_id for r in rules):
                continue
            control = self._get_scf_control(scf_control_id)
            mapping = ControlMapping(
                evidence_normalized_id=evidence.normalized_id,
                control_id=control.id,
                mapping_rule=f"job_target:{scf_control_id}",
                confidence=_confidence_score(evidence.confidence),
            )
            self.db.add(mapping)
            mappings.append(mapping)

        if mappings:
            self.db.flush()
        return mappings

    def map_evidence(
        self,
        evidence: NormalizedEvidence,
        target_controls: list[str] | None = None,
    ) -> list[ControlMapping]:
        """Legacy mapping for normalized_evidence rows."""
        mappings: list[ControlMapping] = []
        for control_id in target_controls or []:
            control = self._get_scf_control(control_id)
            mapping = ControlMapping(
                evidence_id=evidence.id,
                control_id=control.id,
                mapping_rule=f"job_target:{control_id}",
                confidence=1.0,
            )
            self.db.add(mapping)
            mappings.append(mapping)
        if mappings:
            self.db.flush()
        return mappings

    def _matching_rules(
        self,
        canonical_evidence_type: str,
        provider,
    ) -> list[ControlEvidenceMapping]:
        return (
            self.db.query(ControlEvidenceMapping)
            .filter(
                ControlEvidenceMapping.framework == SCF_FRAMEWORK,
                ControlEvidenceMapping.evidence_type == canonical_evidence_type,
                ControlEvidenceMapping.provider == provider,
            )
            .all()
        )

    def _get_scf_control(self, control_id: str) -> ComplianceControl:
        control = (
            self.db.query(ComplianceControl)
            .filter(
                ComplianceControl.framework == SCF_FRAMEWORK,
                ComplianceControl.control_id == control_id,
            )
            .first()
        )
        if control:
            return control
        control = ComplianceControl(
            framework=SCF_FRAMEWORK,
            control_id=control_id,
            title=f"SCF {control_id}",
            description=f"SCF control {control_id}",
        )
        self.db.add(control)
        self.db.flush()
        return control

    def _already_mapped(self, normalized_id, rule_mapping_id) -> bool:
        return (
            self.db.query(ControlMapping)
            .filter(
                ControlMapping.evidence_normalized_id == normalized_id,
                ControlMapping.rule_mapping_id == rule_mapping_id,
            )
            .first()
            is not None
        )


def _confidence_score(confidence) -> float:
    return {"high": 1.0, "medium": 0.7, "low": 0.4}.get(
        confidence.value if hasattr(confidence, "value") else str(confidence),
        0.7,
    )


def evaluate_against_rule(evidence: EvidenceNormalized, rule: ControlEvidenceMapping) -> bool:
    """Evaluate normalized evidence against a mapping rule."""
    if evidence.result == NormalizedResult.NO_EVIDENCE:
        return not rule.required
    if evidence.result == NormalizedResult.PASS:
        return True
    if evidence.result == NormalizedResult.PARTIAL:
        return not rule.required
    return False
