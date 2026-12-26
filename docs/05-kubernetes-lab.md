# Kubernetes lab: cluster basics, workloads and rollout

**Status as of 2026-12-26:** B1 complete · B2 in progress.  
This is a hands-on learning track (B-CKA), not a claim of CKA certification.

## Environment

| Item | Version / value |
|---|---|
| Host | Windows + WSL2 Ubuntu 24.04.5 |
| Container runtime | Docker 29.1.3 (systemd enabled and active) |
| kind | v0.33.0 |
| kubectl | v1.38.0 |
| Cluster / context | `cka-lab` / `kind-cka-lab` |
| Nodes | `cka-lab-control-plane` (control-plane), `cka-lab-worker`, `cka-lab-worker2` |
| Kubernetes / runtime | v1.37.0 / containerd 2.3.4; all three nodes Ready |

The kind node image came from `m.daocloud.io/docker.io/kindest/node:v1.37.0` after direct Docker Hub pulls timed out. A minimal three-node config is in [configs/kind-cka-lab.yaml](../configs/kind-cka-lab.yaml):

```bash
kind create cluster --name cka-lab \
  --image m.daocloud.io/docker.io/kindest/node:v1.37.0 \
  --config configs/kind-cka-lab.yaml
kubectl --context kind-cka-lab get nodes -o wide
```

## B1 — Cluster basics and global view ✅

### The request path I can explain

```text
kubectl → kube-apiserver → etcd (read/write state)
               ↑
       kube-scheduler / kube-controller-manager watch and update objects
               ↑
       kubelet on each node sees Pods assigned to it
               ↓ CRI
       containerd → starts the Pod's containers
```

- `kubectl` talks to the apiserver, not directly to kubelet or containerd.
- The scheduler chooses a node. The controller manager drives control loops (for example, desired replica count). The kubelet reports node status and asks the container runtime to start containers.
- In kind, Docker creates three outer "node containers"; inside each node, kubelet + containerd run the Pods. The nodes share the WSL2 kernel; containers are isolated with namespaces and cgroups, not separate kernels.
- `kubelet` is a systemd service on each node, **not a Pod**. `kube-proxy` and `kindnet` are DaemonSet Pods; CoreDNS is a Deployment Pod.

### Component map (local kind cluster, `kube-system`)

```text
Kubernetes Cluster
├── Static Pods (managed by kubelet)
│   ├── kube-apiserver
│   ├── etcd
│   ├── kube-controller-manager
│   └── kube-scheduler
├── DaemonSet Pods
│   ├── kube-proxy
│   └── kindnet
├── Deployment Pods
│   └── coredns
└── Not a Pod
    └── kubelet (systemd service)
```

Static Pod manifests are read by the kubelet from `/etc/kubernetes/manifests`. The kubelet registers mirror Pods so they can be seen with `kubectl get pods -n kube-system`. Names with a `-cka-lab-control-plane` suffix in this cluster identify the local kind control-plane components. Managed cloud clusters may expose control planes differently.

### Contexts and namespaces

- A kubeconfig **context** ties together a cluster, a user and a default namespace.
- `kubectl config set-context --current --namespace=cka-practice` changes only the current context's default namespace; I switched back to `default` afterward.
- `-n <namespace>` overrides the namespace for one command only. Switching namespaces does not delete Pods in another namespace.

The B1 self-check covered six questions on this request chain, static Pods, kind's Docker layering and context/namespace behaviour. These were reviewed and marked correct in the original lab notes.

## B2 — Workloads and rollout 🟡

### Done

- Deployed **nginx** as a **Deployment with 3 replicas**.
- Verified the **Deployment → ReplicaSet → Pod** ownership chain and label selectors.
- Changed the Pod template to trigger a **rolling update**.
- Used `kubectl rollout undo` to **roll back** and watched the old/new ReplicaSet replicas switch.

Representative commands for the workflow:

```bash
kubectl --context kind-cka-lab create deployment nginx --image=nginx --replicas=3
kubectl --context kind-cka-lab get deploy,rs,pods --show-labels
kubectl --context kind-cka-lab set image deployment/nginx nginx=nginx:1.27
kubectl --context kind-cka-lab rollout status deployment/nginx
kubectl --context kind-cka-lab rollout undo deployment/nginx
kubectl --context kind-cka-lab get rs,pods
```

### Not yet done

- `startup` / `readiness` / `liveness` probes.
- ConfigMap / Secret injection.
- Dockerfile for a vLLM image, then Deployment and Service exposure.
- `rollout status` / event deep-dive as a written exercise.

After that, continue with B3 scheduling and resource management. Later CKA-track topics such as RBAC, Ingress/NetworkPolicy, storage and kubeadm/etcd are not yet covered.

## Scope

This document records what was actually built and observed in the lab. It is not a copy of a tutorial checklist, and the unchecked items are intentionally left visible.
