"""
Observability Stack — Prometheus/Grafana configuration, SLO tracking,
alerting rules, and incident management for health tech platforms.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Dict, List, Optional, Tuple


class AlertSeverity(Enum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class SLOStatus(Enum):
    MET = "met"
    AT_RISK = "at_risk"
    BREACHED = "breached"


class IncidentSeverity(Enum):
    SEV1 = "sev1"
    SEV2 = "sev2"
    SEV3 = "sev3"
    SEV4 = "sev4"


class IncidentStatus(Enum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATED = "mitigated"
    RESOLVED = "resolved"


@dataclass
class AlertRule:
    name: str
    expression: str
    severity: AlertSeverity
    description: str
    duration: str = "5m"
    labels: Dict[str, str] = field(default_factory=dict)
    annotations: Dict[str, str] = field(default_factory=dict)
    enabled: bool = True


@dataclass
class SLO:
    name: str
    service: str
    target_percentage: float
    window_days: int = 30
    current_percentage: float = 100.0
    error_budget_remaining: float = 100.0
    status: SLOStatus = SLOStatus.MET

    def update_current(self, current: float):
        self.current_percentage = current
        self.error_budget_remaining = max(
            0.0,
            ((current - self.target_percentage)
             / (100.0 - self.target_percentage)) * 100.0
        ) if self.target_percentage < 100.0 else (100.0 if current >= 100.0 else 0.0)
        if current >= self.target_percentage:
            self.status = SLOStatus.MET
        elif self.error_budget_remaining > 20.0:
            self.status = SLOStatus.AT_RISK
        else:
            self.status = SLOStatus.BREACHED


@dataclass
class GrafanaDashboard:
    uid: str
    title: str
    panels: List[dict] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    refresh_interval: str = "30s"


@dataclass
class Incident:
    id: str
    title: str
    severity: IncidentSeverity
    status: IncidentStatus = IncidentStatus.OPEN
    created_at: str = ""
    resolved_at: Optional[str] = None
    description: str = ""
    root_cause: Optional[str] = None
    action_items: List[str] = field(default_factory=list)
    affected_services: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat()


class PrometheusConfig:
    """Manages Prometheus alerting rules and scrape configurations."""

    def __init__(self, scrape_interval: str = "15s", retention: str = "30d"):
        self.scrape_interval = scrape_interval
        self.retention = retention
        self._alert_rules: Dict[str, AlertRule] = {}
        self._scrape_targets: Dict[str, dict] = {}

    def add_alert_rule(self, rule: AlertRule) -> bool:
        if not self._validate_rule_name(rule.name):
            raise ValueError(f"Invalid rule name: {rule.name}")
        if rule.name in self._alert_rules:
            raise ValueError(f"Alert rule already exists: {rule.name}")
        if not self._validate_duration(rule.duration):
            raise ValueError(f"Invalid duration format: {rule.duration}")
        self._alert_rules[rule.name] = rule
        return True

    def update_alert_rule(self, name: str, **kwargs) -> bool:
        rule = self._alert_rules.get(name)
        if not rule:
            return False
        for key, value in kwargs.items():
            if hasattr(rule, key):
                setattr(rule, key, value)
        return True

    def delete_alert_rule(self, name: str) -> bool:
        if name not in self._alert_rules:
            return False
        del self._alert_rules[name]
        return True

    def get_alert_rule(self, name: str) -> Optional[AlertRule]:
        return self._alert_rules.get(name)

    def list_alert_rules(self, severity: Optional[AlertSeverity] = None) -> List[str]:
        rules = self._alert_rules.values()
        if severity:
            rules = [r for r in rules if r.severity == severity]
        return sorted(r.name for r in rules)

    def enable_rule(self, name: str) -> bool:
        rule = self._alert_rules.get(name)
        if not rule:
            return False
        rule.enabled = True
        return True

    def disable_rule(self, name: str) -> bool:
        rule = self._alert_rules.get(name)
        if not rule:
            return False
        rule.enabled = False
        return True

    def add_scrape_target(self, name: str, endpoint: str,
                          interval: Optional[str] = None,
                          labels: Optional[Dict[str, str]] = None) -> bool:
        if name in self._scrape_targets:
            raise ValueError(f"Scrape target already exists: {name}")
        self._scrape_targets[name] = {
            "endpoint": endpoint,
            "interval": interval or self.scrape_interval,
            "labels": labels or {},
        }
        return True

    def remove_scrape_target(self, name: str) -> bool:
        if name not in self._scrape_targets:
            return False
        del self._scrape_targets[name]
        return True

    def list_scrape_targets(self) -> List[str]:
        return sorted(self._scrape_targets.keys())

    def generate_config(self) -> dict:
        alert_groups = []
        rules = [r for r in self._alert_rules.values() if r.enabled]
        if rules:
            alert_groups.append({
                "name": "platform-alerts",
                "rules": [{
                    "alert": r.name,
                    "expr": r.expression,
                    "for": r.duration,
                    "labels": {**r.labels, "severity": r.severity.value},
                    "annotations": r.annotations,
                } for r in rules]
            })
        scrape_configs = [{
            "job_name": name,
            "static_configs": [{"targets": [cfg["endpoint"]]}],
            "scrape_interval": cfg["interval"],
            "labels": cfg["labels"],
        } for name, cfg in self._scrape_targets.items()]

        return {
            "global": {
                "scrape_interval": self.scrape_interval,
                "evaluation_interval": self.scrape_interval,
            },
            "rule_files": alert_groups,
            "scrape_configs": scrape_configs,
        }

    @staticmethod
    def _validate_rule_name(name: str) -> bool:
        return bool(re.match(r'^[A-Za-z][A-Za-z0-9_-]{2,63}$', name))

    @staticmethod
    def _validate_duration(duration: str) -> bool:
        return bool(re.match(r'^\d+[smhd]$', duration))


class SLOTracker:
    """Tracks SLOs (Service Level Objectives) with error budget management."""

    def __init__(self):
        self._slos: Dict[str, SLO] = {}

    def create_slo(self, name: str, service: str, target: float,
                   window_days: int = 30) -> SLO:
        if name in self._slos:
            raise ValueError(f"SLO already exists: {name}")
        if not (90.0 <= target <= 100.0):
            raise ValueError(f"Target must be between 90.0 and 100.0: {target}")
        if window_days < 1 or window_days > 365:
            raise ValueError(f"Window must be 1-365 days: {window_days}")
        slo = SLO(name=name, service=service, target_percentage=target,
                  window_days=window_days)
        self._slos[name] = slo
        return slo

    def get_slo(self, name: str) -> Optional[SLO]:
        return self._slos.get(name)

    def update_slo(self, name: str, current_value: float) -> Optional[SLO]:
        slo = self._slos.get(name)
        if not slo:
            return None
        slo.update_current(current_value)
        return slo

    def list_slos(self, status: Optional[SLOStatus] = None) -> List[str]:
        slos = self._slos.values()
        if status:
            slos = [s for s in slos if s.status == status]
        return sorted(s.name for s in slos)

    def delete_slo(self, name: str) -> bool:
        if name not in self._slos:
            return False
        del self._slos[name]
        return True

    def get_breached_slos(self) -> List[SLO]:
        return [s for s in self._slos.values()
                if s.status == SLOStatus.BREACHED]

    def get_at_risk_slos(self) -> List[SLO]:
        return [s for s in self._slos.values()
                if s.status == SLOStatus.AT_RISK]

    def generate_report(self) -> dict:
        slos = list(self._slos.values())
        return {
            "total_slos": len(slos),
            "met": len([s for s in slos if s.status == SLOStatus.MET]),
            "at_risk": len([s for s in slos if s.status == SLOStatus.AT_RISK]),
            "breached": len([s for s in slos if s.status == SLOStatus.BREACHED]),
            "slos": [{
                "name": s.name,
                "service": s.service,
                "target": s.target_percentage,
                "current": s.current_percentage,
                "error_budget_remaining": s.error_budget_remaining,
                "status": s.status.value,
            } for s in slos]
        }


class GrafanaDashboardManager:
    """Manages Grafana dashboard provisioning and configuration."""

    def __init__(self):
        self._dashboards: Dict[str, GrafanaDashboard] = {}

    def create_dashboard(self, uid: str, title: str,
                         tags: Optional[List[str]] = None) -> GrafanaDashboard:
        if uid in self._dashboards:
            raise ValueError(f"Dashboard already exists: {uid}")
        if not re.match(r'^[a-z][a-z0-9-]{2,63}$', uid):
            raise ValueError(f"Invalid dashboard UID: {uid}")
        dashboard = GrafanaDashboard(uid=uid, title=title,
                                      tags=tags or [])
        self._dashboards[uid] = dashboard
        return dashboard

    def get_dashboard(self, uid: str) -> Optional[GrafanaDashboard]:
        return self._dashboards.get(uid)

    def delete_dashboard(self, uid: str) -> bool:
        if uid not in self._dashboards:
            return False
        del self._dashboards[uid]
        return True

    def list_dashboards(self) -> List[str]:
        return sorted(self._dashboards.keys())

    def add_panel(self, dashboard_uid: str, panel: dict) -> bool:
        dashboard = self._dashboards.get(dashboard_uid)
        if not dashboard:
            return False
        if "title" not in panel or "type" not in panel:
            raise ValueError("Panel must have 'title' and 'type'")
        panel["id"] = len(dashboard.panels) + 1
        dashboard.panels.append(panel)
        return True

    def remove_panel(self, dashboard_uid: str, panel_id: int) -> bool:
        dashboard = self._dashboards.get(dashboard_uid)
        if not dashboard:
            return False
        dashboard.panels = [p for p in dashboard.panels if p.get("id") != panel_id]
        return True

    def export_dashboard(self, uid: str) -> Optional[dict]:
        dashboard = self._dashboards.get(uid)
        if not dashboard:
            return None
        return {
            "dashboard": {
                "uid": dashboard.uid,
                "title": dashboard.title,
                "tags": dashboard.tags,
                "panels": dashboard.panels,
                "refresh": dashboard.refresh_interval,
            },
            "overwrite": True,
        }


class IncidentManager:
    """Manages incidents, post-mortems, and runbooks."""

    def __init__(self):
        self._incidents: Dict[str, Incident] = {}
        self._counter: int = 0

    def create_incident(self, title: str, severity: IncidentSeverity,
                        description: str = "",
                        affected_services: Optional[List[str]] = None) -> Incident:
        self._counter += 1
        inc_id = f"INC-{self._counter:04d}"
        incident = Incident(
            id=inc_id, title=title, severity=severity,
            description=description,
            affected_services=affected_services or [],
        )
        self._incidents[inc_id] = incident
        return incident

    def get_incident(self, inc_id: str) -> Optional[Incident]:
        return self._incidents.get(inc_id)

    def update_status(self, inc_id: str, status: IncidentStatus) -> bool:
        incident = self._incidents.get(inc_id)
        if not incident:
            return False
        incident.status = status
        if status == IncidentStatus.RESOLVED:
            incident.resolved_at = datetime.utcnow().isoformat()
        return True

    def add_root_cause(self, inc_id: str, root_cause: str) -> bool:
        incident = self._incidents.get(inc_id)
        if not incident:
            return False
        incident.root_cause = root_cause
        return True

    def add_action_item(self, inc_id: str, action: str) -> bool:
        incident = self._incidents.get(inc_id)
        if not incident:
            return False
        incident.action_items.append(action)
        return True

    def list_incidents(self, status: Optional[IncidentStatus] = None,
                       severity: Optional[IncidentSeverity] = None) -> List[str]:
        incidents = self._incidents.values()
        if status:
            incidents = [i for i in incidents if i.status == status]
        if severity:
            incidents = [i for i in incidents if i.severity == severity]
        return sorted(i.id for i in incidents)

    def get_open_incidents(self) -> List[Incident]:
        return [i for i in self._incidents.values()
                if i.status in (IncidentStatus.OPEN, IncidentStatus.INVESTIGATING)]

    def generate_postmortem(self, inc_id: str) -> Optional[dict]:
        incident = self._incidents.get(inc_id)
        if not incident:
            return None
        return {
            "incident_id": incident.id,
            "title": incident.title,
            "severity": incident.severity.value,
            "created_at": incident.created_at,
            "resolved_at": incident.resolved_at,
            "description": incident.description,
            "root_cause": incident.root_cause,
            "action_items": incident.action_items,
            "affected_services": incident.affected_services,
            "status": incident.status.value,
        }
