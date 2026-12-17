# aykc2whw Helm Chart

Ez a Helm chart a két-tier Kubernetes házi feladat összes erőforrását telepíti az `aykc2w` namespace-be:
- **Python backend:** `python-backend` Deployment (2 replika), ClusterIP Service (`6767`), `python-hpa` (2–5 replika, 50% CPU)
- **Nginx frontend:** `nginx-frontend` Deployment, NodePort Service (`31676`), `nginx-config` ConfigMap
- **Load generator:** `python-load-generator` Deployment (közös Python image), `load-generator-config` ConfigMap

## Konfiguráció
A fő paraméterek (image, replikák, CPU/RAM request és limit, HPA, NodePort, terhelésgenerátor beállítások) a `values.yaml` fájlban módosíthatók a template-ek átírása nélkül.

## Használat
```bash
helm lint ./helm/webapp
./deploy.sh                       # telepítés / frissítés
helm status webapp -n aykc2w      # státusz ellenőrzése
helm uninstall webapp -n aykc2w   # eltávolítás (a namespace megmarad)
```
