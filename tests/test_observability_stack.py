"""Tests for Observability Stack."""
import pytest
from src.observability_stack import (
    PrometheusConfig, AlertRule, AlertSeverity, SLOTracker, SLO,
    SLOStatus, GrafanaDashboardManager, IncidentManager,
    IncidentSeverity, IncidentStatus,
)


@pytest.fixture
def prom():
    return PrometheusConfig()


@pytest.fixture
def slo_tracker():
    return SLOTracker()


@pytest.fixture
def dashboard_mgr():
    return GrafanaDashboardManager()


@pytest.fixture
def incident_mgr():
    return IncidentManager()


@pytest.fixture
def sample_rule():
    return AlertRule(
        name="HighCPU",
        expression='avg(rate(cpu_usage[5m])) > 0.8',
        severity=AlertSeverity.WARNING,
        description="CPU usage above 80%",
    )


class TestPrometheusConfig:
    def test_add_alert_rule(self, prom, sample_rule):
        assert prom.add_alert_rule(sample_rule) is True

    def test_duplicate_alert_rule(self, prom, sample_rule):
        prom.add_alert_rule(sample_rule)
        with pytest.raises(ValueError, match="already exists"):
            prom.add_alert_rule(sample_rule)

    def test_invalid_rule_name(self, prom):
        rule = AlertRule(name="!bad", expression="x", severity=AlertSeverity.INFO,
                         description="bad")
        with pytest.raises(ValueError, match="Invalid rule name"):
            prom.add_alert_rule(rule)

    def test_invalid_duration(self, prom):
        rule = AlertRule(name="ValidName", expression="x",
                         severity=AlertSeverity.INFO, description="d",
                         duration="bad")
        with pytest.raises(ValueError, match="Invalid duration"):
            prom.add_alert_rule(rule)

    def test_delete_alert_rule(self, prom, sample_rule):
        prom.add_alert_rule(sample_rule)
        assert prom.delete_alert_rule("HighCPU") is True
        assert prom.get_alert_rule("HighCPU") is None

    def test_delete_nonexistent(self, prom):
        assert prom.delete_alert_rule("nope") is False

    def test_list_rules_by_severity(self, prom, sample_rule):
        prom.add_alert_rule(sample_rule)
        crit = AlertRule(name="CritAlert", expression="x",
                         severity=AlertSeverity.CRITICAL, description="c")
        prom.add_alert_rule(crit)
        assert prom.list_alert_rules(AlertSeverity.WARNING) == ["HighCPU"]

    def test_enable_disable_rule(self, prom, sample_rule):
        prom.add_alert_rule(sample_rule)
        prom.disable_rule("HighCPU")
        assert prom.get_alert_rule("HighCPU").enabled is False
        prom.enable_rule("HighCPU")
        assert prom.get_alert_rule("HighCPU").enabled is True

    def test_add_scrape_target(self, prom):
        assert prom.add_scrape_target("node-exporter", "localhost:9100") is True

    def test_duplicate_scrape_target(self, prom):
        prom.add_scrape_target("node-exporter", "localhost:9100")
        with pytest.raises(ValueError, match="already exists"):
            prom.add_scrape_target("node-exporter", "localhost:9100")

    def test_remove_scrape_target(self, prom):
        prom.add_scrape_target("node-exporter", "localhost:9100")
        assert prom.remove_scrape_target("node-exporter") is True

    def test_generate_config(self, prom, sample_rule):
        prom.add_alert_rule(sample_rule)
        prom.add_scrape_target("node", "localhost:9100")
        config = prom.generate_config()
        assert config["global"]["scrape_interval"] == "15s"
        assert len(config["scrape_configs"]) == 1


class TestSLOTracker:
    def test_create_slo(self, slo_tracker):
        slo = slo_tracker.create_slo("api-availability", "api-service", 99.9)
        assert slo.name == "api-availability"
        assert slo.target_percentage == 99.9

    def test_duplicate_slo(self, slo_tracker):
        slo_tracker.create_slo("slo-a", "svc", 99.0)
        with pytest.raises(ValueError, match="already exists"):
            slo_tracker.create_slo("slo-a", "svc", 99.0)

    def test_invalid_target(self, slo_tracker):
        with pytest.raises(ValueError, match="between 90.0"):
            slo_tracker.create_slo("slo-a", "svc", 50.0)

    def test_invalid_window(self, slo_tracker):
        with pytest.raises(ValueError, match="1-365"):
            slo_tracker.create_slo("slo-a", "svc", 99.0, window_days=0)

    def test_update_slo_met(self, slo_tracker):
        slo_tracker.create_slo("slo-a", "svc", 99.0)
        slo = slo_tracker.update_slo("slo-a", 99.5)
        assert slo.status == SLOStatus.MET

    def test_update_slo_breached(self, slo_tracker):
        slo_tracker.create_slo("slo-a", "svc", 99.9)
        slo = slo_tracker.update_slo("slo-a", 95.0)
        assert slo.status == SLOStatus.BREACHED

    def test_get_breached(self, slo_tracker):
        slo_tracker.create_slo("slo-a", "svc", 99.9)
        slo_tracker.update_slo("slo-a", 95.0)
        assert len(slo_tracker.get_breached_slos()) == 1

    def test_delete_slo(self, slo_tracker):
        slo_tracker.create_slo("slo-a", "svc", 99.0)
        assert slo_tracker.delete_slo("slo-a") is True

    def test_generate_report(self, slo_tracker):
        slo_tracker.create_slo("slo-a", "svc", 99.0)
        report = slo_tracker.generate_report()
        assert report["total_slos"] == 1


class TestGrafanaDashboardManager:
    def test_create_dashboard(self, dashboard_mgr):
        db = dashboard_mgr.create_dashboard("cluster-overview", "Cluster Overview")
        assert db.uid == "cluster-overview"

    def test_duplicate_dashboard(self, dashboard_mgr):
        dashboard_mgr.create_dashboard("db-a", "Dashboard A")
        with pytest.raises(ValueError, match="already exists"):
            dashboard_mgr.create_dashboard("db-a", "Dashboard A")

    def test_invalid_uid(self, dashboard_mgr):
        with pytest.raises(ValueError, match="Invalid dashboard UID"):
            dashboard_mgr.create_dashboard("BAD!", "Bad")

    def test_add_panel(self, dashboard_mgr):
        dashboard_mgr.create_dashboard("db-a", "Dashboard A")
        assert dashboard_mgr.add_panel("db-a", {"title": "CPU", "type": "graph"}) is True

    def test_add_panel_missing_fields(self, dashboard_mgr):
        dashboard_mgr.create_dashboard("db-a", "Dashboard A")
        with pytest.raises(ValueError, match="must have"):
            dashboard_mgr.add_panel("db-a", {"title": "CPU"})

    def test_export_dashboard(self, dashboard_mgr):
        dashboard_mgr.create_dashboard("db-a", "Dashboard A", tags=["platform"])
        dashboard_mgr.add_panel("db-a", {"title": "CPU", "type": "graph"})
        export = dashboard_mgr.export_dashboard("db-a")
        assert export["dashboard"]["uid"] == "db-a"
        assert len(export["dashboard"]["panels"]) == 1

    def test_delete_dashboard(self, dashboard_mgr):
        dashboard_mgr.create_dashboard("db-a", "Dashboard A")
        assert dashboard_mgr.delete_dashboard("db-a") is True
        assert dashboard_mgr.get_dashboard("db-a") is None


class TestIncidentManager:
    def test_create_incident(self, incident_mgr):
        inc = incident_mgr.create_incident("DB outage", IncidentSeverity.SEV1)
        assert inc.id == "INC-0001"

    def test_update_status(self, incident_mgr):
        inc = incident_mgr.create_incident("issue", IncidentSeverity.SEV2)
        incident_mgr.update_status(inc.id, IncidentStatus.RESOLVED)
        assert incident_mgr.get_incident(inc.id).status == IncidentStatus.RESOLVED
        assert incident_mgr.get_incident(inc.id).resolved_at is not None

    def test_add_root_cause(self, incident_mgr):
        inc = incident_mgr.create_incident("issue", IncidentSeverity.SEV2)
        incident_mgr.add_root_cause(inc.id, "Memory leak")
        assert incident_mgr.get_incident(inc.id).root_cause == "Memory leak"

    def test_add_action_item(self, incident_mgr):
        inc = incident_mgr.create_incident("issue", IncidentSeverity.SEV3)
        incident_mgr.add_action_item(inc.id, "Add memory limits")
        assert len(incident_mgr.get_incident(inc.id).action_items) == 1

    def test_list_by_status(self, incident_mgr):
        incident_mgr.create_incident("a", IncidentSeverity.SEV1)
        inc2 = incident_mgr.create_incident("b", IncidentSeverity.SEV2)
        incident_mgr.update_status(inc2.id, IncidentStatus.RESOLVED)
        open_incs = incident_mgr.list_incidents(status=IncidentStatus.OPEN)
        assert len(open_incs) == 1

    def test_get_open_incidents(self, incident_mgr):
        incident_mgr.create_incident("a", IncidentSeverity.SEV1)
        assert len(incident_mgr.get_open_incidents()) == 1

    def test_generate_postmortem(self, incident_mgr):
        inc = incident_mgr.create_incident("outage", IncidentSeverity.SEV1,
                                           description="Full outage",
                                           affected_services=["api"])
        incident_mgr.add_root_cause(inc.id, "DNS failure")
        pm = incident_mgr.generate_postmortem(inc.id)
        assert pm["root_cause"] == "DNS failure"
        assert pm["severity"] == "sev1"

    def test_generate_postmortem_nonexistent(self, incident_mgr):
        assert incident_mgr.generate_postmortem("INC-9999") is None
