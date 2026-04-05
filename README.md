# interact-azure-devops-platform-poc

Azure DevOps Platform Engineering POC for Health Tech environments.

## Overview

This project demonstrates platform engineering capabilities for Azure-based health tech infrastructure:

- **Terraform Module Manager** - Registry for reusable Terraform modules with validation, compliance checks, and version management
- **AKS Platform Manager** - Azure Kubernetes Service cluster lifecycle management including provisioning, scaling, upgrades, and namespace isolation
- **Observability Stack** - Prometheus/Grafana configuration management with SLO tracking, alerting rules, and dashboard provisioning

## Architecture

```
Platform Layer
├── Terraform Module Registry (IaC)
│   ├── Module validation & compliance
│   ├── Version management
│   └── Remote state configuration
├── AKS Platform (Container Orchestration)
│   ├── Cluster lifecycle management
│   ├── Namespace & RBAC isolation
│   ├── Helm release management
│   └── Network policy enforcement
└── Observability Stack (SRE)
    ├── Prometheus metrics & alerts
    ├── Grafana dashboard provisioning
    ├── SLO/SLA tracking
    └── Incident runbook management
```

## Tech Stack

- **Cloud:** Azure (AKS, Storage, Key Vault, Policy)
- **IaC:** Terraform (modules, remote state, workspaces)
- **Containers:** Kubernetes, Docker, Helm, ArgoCD
- **CI/CD:** Azure DevOps Pipelines, GitHub Actions
- **Observability:** Prometheus, Grafana, Azure Monitor
- **Security:** Azure Policy, RBAC, Defender for Cloud
- **Language:** Python 3.10+

## Quick Start

```bash
pip install -r requirements.txt
python -m pytest tests/ -v
```

## Project Structure

```
src/
├── terraform_module_manager.py  # Terraform module registry & validation
├── aks_platform.py              # AKS cluster lifecycle management
└── observability_stack.py       # Prometheus/Grafana & SLO tracking
tests/
├── test_terraform_module_manager.py
├── test_aks_platform.py
└── test_observability_stack.py
config/
├── terraform_backend.json       # Terraform backend configuration
└── aks_config.yaml              # AKS cluster configuration
```
