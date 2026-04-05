"""Tests for AKS Platform Manager."""
import pytest
from src.aks_platform import (
    AKSPlatformManager, AKSCluster, NodePool, NodePoolMode,
    Namespace, NetworkPolicyType, HelmRelease, ClusterStatus,
)


@pytest.fixture
def manager():
    return AKSPlatformManager()


@pytest.fixture
def cluster(manager):
    return manager.create_cluster(
        "aks-healthtech", "rg-aks", "uksouth", "1.29", "healthtech")


@pytest.fixture
def system_pool():
    return NodePool(name="systempool", vm_size="Standard_D4s_v3",
                    min_count=2, max_count=5, mode=NodePoolMode.SYSTEM)


@pytest.fixture
def user_pool():
    return NodePool(name="workloadpool", vm_size="Standard_D8s_v3",
                    min_count=3, max_count=10, mode=NodePoolMode.USER)


class TestClusterLifecycle:
    def test_create_cluster(self, cluster):
        assert cluster.name == "aks-healthtech"
        assert cluster.kubernetes_version == "1.29"

    def test_create_duplicate(self, manager, cluster):
        with pytest.raises(ValueError, match="already exists"):
            manager.create_cluster("aks-healthtech", "rg", "uksouth", "1.29", "x")

    def test_create_invalid_name(self, manager):
        with pytest.raises(ValueError, match="Invalid cluster name"):
            manager.create_cluster("BAD NAME!", "rg", "uksouth", "1.29", "x")

    def test_create_invalid_location(self, manager):
        with pytest.raises(ValueError, match="Unsupported location"):
            manager.create_cluster("good-name", "rg", "mars", "1.29", "x")

    def test_create_invalid_version(self, manager):
        with pytest.raises(ValueError, match="Unsupported version"):
            manager.create_cluster("good-name", "rg", "uksouth", "1.99", "x")

    def test_get_cluster(self, manager, cluster):
        assert manager.get_cluster("aks-healthtech") is not None

    def test_get_nonexistent(self, manager):
        assert manager.get_cluster("nope") is None

    def test_list_clusters(self, manager, cluster):
        assert "aks-healthtech" in manager.list_clusters()

    def test_delete_cluster(self, manager, cluster):
        assert manager.delete_cluster("aks-healthtech") is True
        assert manager.get_cluster("aks-healthtech") is None

    def test_start_stop(self, manager, cluster):
        manager.start_cluster("aks-healthtech")
        assert cluster.status == ClusterStatus.RUNNING
        manager.stop_cluster("aks-healthtech")
        assert cluster.status == ClusterStatus.STOPPED

    def test_upgrade_cluster(self, manager, cluster):
        manager.start_cluster("aks-healthtech")
        assert manager.upgrade_cluster("aks-healthtech", "1.30") is True
        assert cluster.kubernetes_version == "1.30"

    def test_upgrade_skip_version(self, manager):
        c = manager.create_cluster("test-c", "rg", "uksouth", "1.27", "x")
        with pytest.raises(ValueError, match="one minor version"):
            manager.upgrade_cluster("test-c", "1.29")

    def test_upgrade_downgrade(self, manager):
        c = manager.create_cluster("test-c", "rg", "uksouth", "1.29", "x")
        with pytest.raises(ValueError, match="newer version"):
            manager.upgrade_cluster("test-c", "1.28")


class TestNodePoolManagement:
    def test_add_node_pool(self, manager, cluster, system_pool):
        assert manager.add_node_pool("aks-healthtech", system_pool) is True

    def test_add_duplicate_pool(self, manager, cluster, system_pool):
        manager.add_node_pool("aks-healthtech", system_pool)
        with pytest.raises(ValueError, match="already exists"):
            manager.add_node_pool("aks-healthtech", system_pool)

    def test_add_pool_invalid_cluster(self, manager, system_pool):
        with pytest.raises(ValueError, match="not found"):
            manager.add_node_pool("nope", system_pool)

    def test_add_pool_invalid_counts(self, manager, cluster):
        pool = NodePool(name="bad", vm_size="x", min_count=10,
                        max_count=5, mode=NodePoolMode.USER)
        with pytest.raises(ValueError, match="cannot exceed"):
            manager.add_node_pool("aks-healthtech", pool)

    def test_scale_node_pool(self, manager, cluster, user_pool):
        manager.add_node_pool("aks-healthtech", user_pool)
        assert manager.scale_node_pool("aks-healthtech", "workloadpool", 7) is True
        assert cluster.node_pools["workloadpool"].current_count == 7

    def test_scale_out_of_range(self, manager, cluster, user_pool):
        manager.add_node_pool("aks-healthtech", user_pool)
        with pytest.raises(ValueError, match="outside range"):
            manager.scale_node_pool("aks-healthtech", "workloadpool", 99)

    def test_remove_user_pool(self, manager, cluster, system_pool, user_pool):
        manager.add_node_pool("aks-healthtech", system_pool)
        manager.add_node_pool("aks-healthtech", user_pool)
        assert manager.remove_node_pool("aks-healthtech", "workloadpool") is True

    def test_cannot_remove_last_system_pool(self, manager, cluster, system_pool):
        manager.add_node_pool("aks-healthtech", system_pool)
        with pytest.raises(ValueError, match="last system"):
            manager.remove_node_pool("aks-healthtech", "systempool")


class TestNamespaceManagement:
    def test_create_namespace(self, manager, cluster):
        ns = Namespace(name="healthtech-app")
        assert manager.create_namespace("aks-healthtech", ns) is True

    def test_create_duplicate_namespace(self, manager, cluster):
        ns = Namespace(name="healthtech-app")
        manager.create_namespace("aks-healthtech", ns)
        with pytest.raises(ValueError, match="already exists"):
            manager.create_namespace("aks-healthtech", ns)

    def test_invalid_namespace_name(self, manager, cluster):
        ns = Namespace(name="BAD!")
        with pytest.raises(ValueError, match="Invalid namespace"):
            manager.create_namespace("aks-healthtech", ns)

    def test_delete_namespace(self, manager, cluster):
        ns = Namespace(name="test-ns")
        manager.create_namespace("aks-healthtech", ns)
        assert manager.delete_namespace("aks-healthtech", "test-ns") is True

    def test_delete_ns_with_releases(self, manager, cluster):
        ns = Namespace(name="test-ns")
        manager.create_namespace("aks-healthtech", ns)
        release = HelmRelease(name="my-app", chart="app", version="1.0",
                              namespace="test-ns")
        manager.install_helm_release("aks-healthtech", release)
        with pytest.raises(ValueError, match="active Helm releases"):
            manager.delete_namespace("aks-healthtech", "test-ns")

    def test_list_namespaces(self, manager, cluster):
        manager.create_namespace("aks-healthtech", Namespace(name="ns-a"))
        manager.create_namespace("aks-healthtech", Namespace(name="ns-b"))
        assert manager.list_namespaces("aks-healthtech") == ["ns-a", "ns-b"]


class TestHelmReleases:
    def test_install_release(self, manager, cluster):
        ns = Namespace(name="app-ns")
        manager.create_namespace("aks-healthtech", ns)
        release = HelmRelease(name="my-app", chart="app", version="1.0",
                              namespace="app-ns")
        assert manager.install_helm_release("aks-healthtech", release) is True

    def test_upgrade_release(self, manager, cluster):
        ns = Namespace(name="app-ns")
        manager.create_namespace("aks-healthtech", ns)
        release = HelmRelease(name="my-app", chart="app", version="1.0",
                              namespace="app-ns")
        manager.install_helm_release("aks-healthtech", release)
        assert manager.upgrade_helm_release("aks-healthtech", "my-app", "2.0") is True

    def test_uninstall_release(self, manager, cluster):
        ns = Namespace(name="app-ns")
        manager.create_namespace("aks-healthtech", ns)
        release = HelmRelease(name="my-app", chart="app", version="1.0",
                              namespace="app-ns")
        manager.install_helm_release("aks-healthtech", release)
        assert manager.uninstall_helm_release("aks-healthtech", "my-app") is True


class TestNetworkPolicy:
    def test_deny_all_policy(self, manager):
        policy = manager.generate_network_policy(NetworkPolicyType.DENY_ALL, "test-ns")
        assert policy["kind"] == "NetworkPolicy"
        assert policy["metadata"]["name"] == "deny-all"

    def test_allow_prometheus_policy(self, manager):
        policy = manager.generate_network_policy(
            NetworkPolicyType.ALLOW_PROMETHEUS, "monitoring")
        assert policy["spec"]["ingress"][0]["ports"][0]["port"] == 9090

    def test_restricted_policy(self, manager):
        policy = manager.generate_network_policy(
            NetworkPolicyType.RESTRICTED, "app-ns")
        assert policy["metadata"]["name"] == "restricted"

    def test_allow_all_policy(self, manager):
        policy = manager.generate_network_policy(
            NetworkPolicyType.ALLOW_ALL, "test-ns")
        assert "Ingress" in policy["spec"]["policyTypes"]
        assert "Egress" in policy["spec"]["policyTypes"]
