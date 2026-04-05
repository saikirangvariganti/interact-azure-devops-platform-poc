"""
AKS Platform Manager — Cluster lifecycle management, namespace isolation,
Helm release management, and network policy enforcement for health tech.
"""
import re
import yaml
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ClusterStatus(Enum):
    PROVISIONING = "provisioning"
    RUNNING = "running"
    UPGRADING = "upgrading"
    SCALING = "scaling"
    STOPPED = "stopped"
    FAILED = "failed"


class NodePoolMode(Enum):
    SYSTEM = "System"
    USER = "User"


class NetworkPolicyType(Enum):
    ALLOW_ALL = "allow-all"
    RESTRICTED = "restricted"
    ALLOW_PROMETHEUS = "allow-prometheus"
    DENY_ALL = "deny-all"


@dataclass
class NodePool:
    name: str
    vm_size: str
    min_count: int
    max_count: int
    mode: NodePoolMode
    os_disk_size_gb: int = 128
    current_count: int = 0
    labels: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if self.current_count == 0:
            self.current_count = self.min_count


@dataclass
class Namespace:
    name: str
    cpu_quota: str = "4"
    memory_quota: str = "8Gi"
    network_policy: NetworkPolicyType = NetworkPolicyType.RESTRICTED
    labels: Dict[str, str] = field(default_factory=dict)


@dataclass
class HelmRelease:
    name: str
    chart: str
    version: str
    namespace: str
    values: Dict = field(default_factory=dict)
    status: str = "pending"


@dataclass
class AKSCluster:
    name: str
    resource_group: str
    location: str
    kubernetes_version: str
    dns_prefix: str
    status: ClusterStatus = ClusterStatus.PROVISIONING
    node_pools: Dict[str, NodePool] = field(default_factory=dict)
    namespaces: Dict[str, Namespace] = field(default_factory=dict)
    helm_releases: Dict[str, HelmRelease] = field(default_factory=dict)
    rbac_enabled: bool = True
    azure_policy_enabled: bool = True
    defender_enabled: bool = True
    network_plugin: str = "azure"
    network_policy: str = "calico"


class AKSPlatformManager:
    """Manages AKS cluster lifecycle for health tech platform."""

    SUPPORTED_VERSIONS = ["1.27", "1.28", "1.29", "1.30"]
    SUPPORTED_LOCATIONS = ["uksouth", "ukwest", "northeurope", "westeurope"]

    def __init__(self):
        self._clusters: Dict[str, AKSCluster] = {}

    def create_cluster(self, name: str, resource_group: str, location: str,
                       kubernetes_version: str, dns_prefix: str) -> AKSCluster:
        if not self._validate_cluster_name(name):
            raise ValueError(f"Invalid cluster name: {name}")
        if location not in self.SUPPORTED_LOCATIONS:
            raise ValueError(f"Unsupported location: {location}")
        if kubernetes_version not in self.SUPPORTED_VERSIONS:
            raise ValueError(f"Unsupported version: {kubernetes_version}")
        if name in self._clusters:
            raise ValueError(f"Cluster already exists: {name}")

        cluster = AKSCluster(
            name=name, resource_group=resource_group,
            location=location, kubernetes_version=kubernetes_version,
            dns_prefix=dns_prefix,
        )
        self._clusters[name] = cluster
        return cluster

    def get_cluster(self, name: str) -> Optional[AKSCluster]:
        return self._clusters.get(name)

    def list_clusters(self) -> List[str]:
        return sorted(self._clusters.keys())

    def delete_cluster(self, name: str) -> bool:
        if name not in self._clusters:
            return False
        del self._clusters[name]
        return True

    def start_cluster(self, name: str) -> bool:
        cluster = self._clusters.get(name)
        if not cluster:
            return False
        if cluster.status == ClusterStatus.RUNNING:
            return True
        cluster.status = ClusterStatus.RUNNING
        return True

    def stop_cluster(self, name: str) -> bool:
        cluster = self._clusters.get(name)
        if not cluster:
            return False
        cluster.status = ClusterStatus.STOPPED
        return True

    def upgrade_cluster(self, name: str, target_version: str) -> bool:
        cluster = self._clusters.get(name)
        if not cluster:
            return False
        if target_version not in self.SUPPORTED_VERSIONS:
            raise ValueError(f"Unsupported version: {target_version}")
        current_idx = self.SUPPORTED_VERSIONS.index(cluster.kubernetes_version)
        target_idx = self.SUPPORTED_VERSIONS.index(target_version)
        if target_idx <= current_idx:
            raise ValueError("Can only upgrade to a newer version")
        if target_idx - current_idx > 1:
            raise ValueError("Can only upgrade one minor version at a time")
        cluster.status = ClusterStatus.UPGRADING
        cluster.kubernetes_version = target_version
        cluster.status = ClusterStatus.RUNNING
        return True

    # --- Node Pool Management ---

    def add_node_pool(self, cluster_name: str, pool: NodePool) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            raise ValueError(f"Cluster not found: {cluster_name}")
        if pool.name in cluster.node_pools:
            raise ValueError(f"Node pool already exists: {pool.name}")
        if pool.min_count > pool.max_count:
            raise ValueError("min_count cannot exceed max_count")
        if pool.min_count < 1:
            raise ValueError("min_count must be >= 1")
        cluster.node_pools[pool.name] = pool
        return True

    def scale_node_pool(self, cluster_name: str, pool_name: str,
                        target_count: int) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return False
        pool = cluster.node_pools.get(pool_name)
        if not pool:
            return False
        if target_count < pool.min_count or target_count > pool.max_count:
            raise ValueError(
                f"Target count {target_count} outside range "
                f"[{pool.min_count}, {pool.max_count}]"
            )
        cluster.status = ClusterStatus.SCALING
        pool.current_count = target_count
        cluster.status = ClusterStatus.RUNNING
        return True

    def remove_node_pool(self, cluster_name: str, pool_name: str) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return False
        if pool_name not in cluster.node_pools:
            return False
        pool = cluster.node_pools[pool_name]
        if pool.mode == NodePoolMode.SYSTEM:
            system_pools = [p for p in cluster.node_pools.values()
                           if p.mode == NodePoolMode.SYSTEM]
            if len(system_pools) <= 1:
                raise ValueError("Cannot remove last system node pool")
        del cluster.node_pools[pool_name]
        return True

    # --- Namespace Management ---

    def create_namespace(self, cluster_name: str, namespace: Namespace) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            raise ValueError(f"Cluster not found: {cluster_name}")
        if not self._validate_namespace_name(namespace.name):
            raise ValueError(f"Invalid namespace name: {namespace.name}")
        if namespace.name in cluster.namespaces:
            raise ValueError(f"Namespace already exists: {namespace.name}")
        cluster.namespaces[namespace.name] = namespace
        return True

    def delete_namespace(self, cluster_name: str, ns_name: str) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return False
        if ns_name not in cluster.namespaces:
            return False
        # Check for helm releases in namespace
        releases_in_ns = [r for r in cluster.helm_releases.values()
                         if r.namespace == ns_name]
        if releases_in_ns:
            raise ValueError(
                f"Cannot delete namespace with active Helm releases: "
                f"{[r.name for r in releases_in_ns]}"
            )
        del cluster.namespaces[ns_name]
        return True

    def get_namespace(self, cluster_name: str, ns_name: str) -> Optional[Namespace]:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return None
        return cluster.namespaces.get(ns_name)

    def list_namespaces(self, cluster_name: str) -> List[str]:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return []
        return sorted(cluster.namespaces.keys())

    # --- Helm Release Management ---

    def install_helm_release(self, cluster_name: str,
                             release: HelmRelease) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            raise ValueError(f"Cluster not found: {cluster_name}")
        if release.namespace not in cluster.namespaces:
            raise ValueError(f"Namespace not found: {release.namespace}")
        if release.name in cluster.helm_releases:
            raise ValueError(f"Release already exists: {release.name}")
        release.status = "deployed"
        cluster.helm_releases[release.name] = release
        return True

    def upgrade_helm_release(self, cluster_name: str, release_name: str,
                             new_version: str, new_values: Optional[Dict] = None) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return False
        release = cluster.helm_releases.get(release_name)
        if not release:
            return False
        release.version = new_version
        if new_values:
            release.values.update(new_values)
        release.status = "deployed"
        return True

    def uninstall_helm_release(self, cluster_name: str,
                                release_name: str) -> bool:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return False
        if release_name not in cluster.helm_releases:
            return False
        del cluster.helm_releases[release_name]
        return True

    def list_helm_releases(self, cluster_name: str,
                           namespace: Optional[str] = None) -> List[str]:
        cluster = self._clusters.get(cluster_name)
        if not cluster:
            return []
        releases = cluster.helm_releases.values()
        if namespace:
            releases = [r for r in releases if r.namespace == namespace]
        return sorted(r.name for r in releases)

    # --- Network Policy ---

    def generate_network_policy(self, policy_type: NetworkPolicyType,
                                namespace: str) -> dict:
        if policy_type == NetworkPolicyType.DENY_ALL:
            return {
                "apiVersion": "networking.k8s.io/v1",
                "kind": "NetworkPolicy",
                "metadata": {"name": "deny-all", "namespace": namespace},
                "spec": {
                    "podSelector": {},
                    "policyTypes": ["Ingress", "Egress"],
                }
            }
        elif policy_type == NetworkPolicyType.ALLOW_PROMETHEUS:
            return {
                "apiVersion": "networking.k8s.io/v1",
                "kind": "NetworkPolicy",
                "metadata": {"name": "allow-prometheus", "namespace": namespace},
                "spec": {
                    "podSelector": {},
                    "ingress": [{"from": [{"namespaceSelector": {
                        "matchLabels": {"name": "monitoring"}
                    }}], "ports": [{"port": 9090, "protocol": "TCP"}]}],
                    "policyTypes": ["Ingress"],
                }
            }
        elif policy_type == NetworkPolicyType.RESTRICTED:
            return {
                "apiVersion": "networking.k8s.io/v1",
                "kind": "NetworkPolicy",
                "metadata": {"name": "restricted", "namespace": namespace},
                "spec": {
                    "podSelector": {},
                    "ingress": [{"from": [{"namespaceSelector": {
                        "matchLabels": {"name": namespace}
                    }}]}],
                    "policyTypes": ["Ingress"],
                }
            }
        else:  # ALLOW_ALL
            return {
                "apiVersion": "networking.k8s.io/v1",
                "kind": "NetworkPolicy",
                "metadata": {"name": "allow-all", "namespace": namespace},
                "spec": {
                    "podSelector": {},
                    "ingress": [{}],
                    "egress": [{}],
                    "policyTypes": ["Ingress", "Egress"],
                }
            }

    # --- Config Loading ---

    @staticmethod
    def load_config(yaml_content: str) -> dict:
        return yaml.safe_load(yaml_content)

    # --- Validation Helpers ---

    @staticmethod
    def _validate_cluster_name(name: str) -> bool:
        return bool(re.match(r'^[a-z][a-z0-9-]{2,62}$', name))

    @staticmethod
    def _validate_namespace_name(name: str) -> bool:
        return bool(re.match(r'^[a-z][a-z0-9-]{1,62}$', name))
