# Multi-Component Cloud-Native Web Application In A Realistic Environment

## 1. Alkalmazás áttekintése (Application Overview)

A projekt egy két-tier (két rétegű), konténerizált webalkalmazás és a hozzá tartozó automatikus terhelésgenerátor Kubernetes alapú telepítését, monitorozását, automatikus skálázását (HPA), hibatűrését, frissítését és Helm csomagolását mutatja be.

A rendszer három fő komponensből áll:
1. **Nginx frontend (`nginx-frontend`):** A hivatalos `nginx:1.27-alpine` image-et használja, ConfigMapből csatolt HTML oldalt szolgál ki, és reverse proxyként továbbítja az API (`/api/message`, `/api/info`, `/api/compute`) és `/health` kéréseket a Python backend Kubernetes Service DNS nevén keresztül (`http://python-backend:6767`). Kívülről egy `NodePort` Service (`31676`) teszi elérhetővé.
2. **Python backend (`python-backend`):** Flask + Gunicorn alapú HTTP API (5000-es konténerport), amely JSON végpontokat (`/api/message`, `/api/info`), CPU-igényes prímszám-számítást (`/api/compute?seconds=...`, max. 15 mp) és egészségellenőrző végpontot (`/health`) biztosít. Kezdetben 2 replikával fut, amelyet a HPA CPU-terhelés alapján 2 és 5 között skáláz.
3. **Python load generator (`python-load-generator`):** Ugyanazt a Python Docker image-et futtatja külön Podként, de `APP_MODE=load-generator` módban. Paramétereit a `load-generator-config` ConfigMapből kapja környezeti változóként (`envFrom`), és párhuzamos (`ThreadPoolExecutor`) HTTP kérésekkel közvetlenül a `python-backend` Service-t terheli.

---

## 2. Architektúra (Architecture)

```mermaid
flowchart LR
    Client["Böngésző / curl (Külső kliens)"] -->|"HTTP :31676"| NginxSvc["nginx-frontend Service (NodePort)"]
    NginxSvc -->|":80"| NginxPod["nginx-frontend Pod (1 replika)"]
    NginxCM["nginx-config ConfigMap (default.conf + index.html)"] -.->|subPath mount| NginxPod
    NginxPod -->|"HTTP DNS: http://python-backend:6767"| PySvc["python-backend Service (ClusterIP)"]
    LoadGen["python-load-generator Pod (1 replika, APP_MODE=load-generator)"] -->|"HTTP DNS: /api/compute"| PySvc
    LoadCM["load-generator-config ConfigMap (envFrom)"] -.->|env vars| LoadGen
    PySvc -->|":5000"| PyPods["python-backend Pods (2-5 replika, APP_MODE=server)"]
    HPA["python-hpa (autoscaling/v2, CPU 50%, 2-5 replika)"] -.->|"skálázza"| PyPods
```

Minden komponens az `aykc2w` namespace-ben fut. A belső kommunikáció kizárólag Kubernetes Service DNS névvel történik (`http://python-backend:6767`), beleégetett Pod IP-címek nélkül.

---

## 3. Docker image elkészítése (Docker Image Creation)

A `python-backend` és a `python-load-generator` **ugyanazt a Docker image-et** használja (`python-app/Dockerfile`), amely a hivatalos `python:3.11-slim` alapra épül, telepíti a függőségeket (`flask`, `requests`, `gunicorn`), megnyitja az `5000`-es portot, és az `APP_MODE` környezeti változó alapján választ üzemmódot:
- `APP_MODE=server` → Gunicorn szerverrel indítja a Flask API-t (`0.0.0.0:5000`).
- `APP_MODE=load-generator` → elindítja a ciklikus, többszálú terhelésgenerátort (`python app.py`).

### Build és feltöltés Docker Hubra

```bash
# 1.0 verzió buildelése és feltöltése
docker build --platform linux/amd64 -t marcellkissss/megajanlott_feladat_python:1.0 ./python-app
docker push marcellkissss/megajanlott_feladat_python:1.0

# 2.0 verzió buildelése és feltöltése (rolling update kísérlethez)
docker build --platform linux/amd64 -t marcellkissss/megajanlott_feladat_python:2.0 ./python-app
docker push marcellkissss/megajanlott_feladat_python:2.0
```

---

## 4. Kubernetes telepítés nyers manifestekkel (Kubernetes Deployment)

A Helm csomagolás előtt az alkalmazás összes komponense önálló Kubernetes YAML manifestként is elkészült a `k8s/` mappában:
- `k8s/python-deployment.yaml` – `python-backend` Deployment (2 replika, `/health` readiness & liveness probe)
- `k8s/python-service.yaml` – `python-backend` ClusterIP Service (`6767 -> 5000`)
- `k8s/python-hpa.yaml` – `python-hpa` (`autoscaling/v2`, 2–5 replika, 50% CPU)
- `k8s/nginx-configmap.yaml` – `nginx-config` ConfigMap (`default.conf` és `index.html`)
- `k8s/nginx-deployment.yaml` – `nginx-frontend` Deployment (1 replika, `subPath` mount)
- `k8s/nginx-service.yaml` – `nginx-frontend` NodePort Service (`80 -> 80`, NodePort `31676`)
- `k8s/load-generator-configmap.yaml` – `load-generator-config` ConfigMap
- `k8s/load-generator-deployment.yaml` – `python-load-generator` Deployment (1 replika, `envFrom`)

### Telepítési parancsok

```bash
kubectl create namespace aykc2w
kubectl apply -f k8s/
```

---

## 5. Terhelésgenerálás (Load Generation)

A `python-load-generator` minden paraméterét a `load-generator-config` ConfigMapből kapja környezeti változóként:

| Paraméter | Leírás | Alapérték (Helm) |
|---|---|---|
| `BACKEND_URL` | Python backend Service URL | `http://python-backend:6767` |
| `REQUEST_INTERVAL` | Várakozási idő két kérés-batch között (mp) | `1` (upgrade tesztben `5`) |
| `COMPUTE_DURATION` | Egy `/api/compute` kérés számítási ideje (mp) | `5` |
| `CONCURRENT_REQUESTS` | Egy batch-ben párhuzamosan indított kérések száma | `3` |

Mivel a ConfigMapből `envFrom`-mal betöltött környezeti változók nem frissülnek automatikusan egy már futó konténerben, a ConfigMap módosítása után mindig újra kell indítani a Deploymentet:

```bash
kubectl apply -f k8s/load-generator-configmap.yaml
kubectl rollout restart deployment/python-load-generator -n aykc2w
```

### Elvégzett terhelési kísérletek

| Kísérlet | `REQUEST_INTERVAL` | `COMPUTE_DURATION` | `CONCURRENT_REQUESTS` | Megfigyelt eredmény |
|---|---|---|---|---|
| **Low load** | `15` | `1` | `1` | Alacsony CPU (`24%/50%`), stabilan 2 replika |
| **Medium load** | `3` | `3` | `2` | Megemelkedett CPU (akár `124%/50%`, `247m` egy Podon) |
| **High load** | `1` | `10` | `10` | Magas CPU (`374%/50%`), HPA felskálázás 2 → 4 → 5 replikára |

---

## 6. Erőforrás-kezelés (Resource Management)

Mindhárom Deployment rendelkezik kötelező CPU és memória `requests` és `limits` beállításokkal:

| Komponens | CPU request | CPU limit | Memory request | Memory limit |
|---|---|---|---|---|
| `python-backend` | `100m` | `500m` | `128Mi` | `256Mi` |
| `nginx-frontend` | `50m` | `250m` | `64Mi` | `128Mi` |
| `python-load-generator` | `50m` | `200m` | `64Mi` | `128Mi` |

### Elméleti kérdések megválaszolása (5. fejezet)

1. **Mi a különbség a CPU request és a CPU limit között?**
   A **CPU request** az a garantált minimális CPU-mennyiség, amelyet a Kubernetes scheduler figyelembe vesz a Pod elhelyezésekor (csak olyan node-ra ütemezi, ahol ennyi szabad kapacitás van). A **CPU limit** a felső korlát amelynél több CPU-t a konténer még üres node esetén sem használhat fel.
2. **Mi történik, ha egy konténer több CPU-t próbál fogyasztani a limitjénél?**
   A CPU tömöríthető erőforrás: a Linux kernel (CFS cgroups) **visszafogja (CPU throttling)** a konténert, így a folyamat lelassul, de **nem kerül leállításra**.
3. **Mi történik, ha egy konténer túllépi a memória limitjét?**
   Ha a konténer túllépi a limitet, a kernel OOMKiller-e azonnal leállítja a folyamatot majd a kubelet újraindítja a konténert.
4. **Miért fontosak a CPU requestek a HPA szempontjából?**
   A HPA a százalékos CPU-kihasználtságot (`averageUtilization: 50`) mindig az aktuális fogyasztás és a **CPU request** hányadosaként számolja ki (`aktuális CPU / CPU request`). CPU request nélkül a HPA nem tud százalékos értéket számolni (`<unknown>/50%`), ezért nem működik az autoscaling.
5. **Melyik komponens fogyasztja a legtöbb CPU-t a nagy terhelésű kísérlet során?**
   A **`python-backend`**, mert az végzi a számításigényes prímszám-keresést.

---

## 7. Horizontal Pod Autoscaling (HPA)

A `python-hpa` (`autoscaling/v2`) a `Deployment/python-backend` replikaszámát szabályozza **2** és **5** között, **50%**-os cél CPU-kihasználtsággal.

### CPU request, CPU utilization és HPA skálázás kapcsolata
Mivel egy `python-backend` Pod CPU requestje `100m`, az 50%-os célkihasználtság átlagosan **`50m` CPU / Pod** értéknek felel meg. A HPA az alábbi képlettel számítja ki a kívánt replikaszámot:

$$\text{desiredReplicas} = \left\lceil \text{currentReplicas} \times \frac{\text{currentMetricValue}}{\text{desiredMetricValue}} \right\rceil$$

Például nagy terhelésnél (`374m` átlagos CPU → `374%`), a képlet 5 fölötti értéket ad, amit a HPA a `maxReplicas: 5` korlát miatt 5-re vág (`ScalingLimited: TooManyReplicas`). A terhelés megszűnése után a Kubernetes alapértelmezett ~5 perces leskálázási stabilizációs ablaka (`stabilizationWindowSeconds: 300`) leteltével a HPA automatikusan visszacsökkenti a replikák számát `2`-re.

### Használt parancsok
```bash
kubectl get hpa -n aykc2w -w
kubectl describe hpa python-hpa -n aykc2w
kubectl top pods -n aykc2w
```

---

## 8. Hibatűrés és automatikus helyreállás (Fault Tolerance)

Mind a `python-backend`, mind az `nginx-frontend` esetében kézzel töröltünk futó Podokat (`kubectl delete pod ... -n aykc2w`), és megfigyeltük a Kubernetes önjavító (self-healing) működését:
- **Python backend Pod törlése:** A `python-backend-59bc96fc7c-fwps2` törlése után néhány másodpercen belül automatikusan elindult a `python-backend-59bc96fc7c-mbzhk` pótló Pod, miközben a másik futó Podnak és a Service-nek köszönhetően a backend végig elérhető maradt.
- **Nginx frontend Pod törlése:** Az egyetlen replikával futó `nginx-frontend` Pod törlésekor egy pillanatnyi megszakadás (`Empty reply from server`) után a Kubernetes azonnal újraindította a Podot, és az oldal ismét kiszolgálta a kéréseket.

### Elméleti kérdések megválaszolása (7.3. fejezet)

1. **Mi a Deployment szerepe?**
   Deklaratívan leírja és fenntartja az alkalmazás kívánt állapotát (image verzió, replikaszám, konfiguráció), kezeli a ReplicaSeteket, valamint biztosítja a leállás nélküli frissítéseket (rolling update) és visszaállítást (rollback).
2. **Mi a ReplicaSet szerepe?**
   Folyamatosan figyeli a selectorhoz tartozó futó Podok számát, és garantálja, hogy mindig pontosan a kívánt számú egészséges Pod fusson. Ha egy Pod leáll vagy törlődik, azonnal újat hoz létre.
3. **Mi a Service szerepe?**
   Stabil, állandó belső IP-címet, DNS nevet (`python-backend`) vagy külső portot (`NodePort`) és automatikus terheléselosztást biztosít az ephemeral (változó IP-jű) Podok elé, és csak a `Ready` állapotú Podokra küld forgalmat.
4. **Miért nem teszi tönkre végleg az alkalmazást egy Pod törlése?**
   Mert a Podok nem önállóan, hanem ReplicaSet/Deployment felügyelete alatt futnak. A control plane azonnal észleli, hogy a futó Podok száma a kívánt érték alá esett, és létrehoz egy új példányt, amelyet a Service a readiness probe sikere után automatikusan felvesz a végpontjai közé.
5. **Mi történik a HPA replikaszámmal egy Python Pod törlésekor?**
   A HPA által meghatározott kívánt replikaszám (`desiredReplicas`) nem csökken le a törlés miatt — a ReplicaSet azonnal elindít egy pótló Podot a meglévő kívánt darabszám fenntartásához.

---

## 9. Helm chart és automatizált telepítés (Helm)

Az összes alkalmazás-erőforrás a `helm/webapp/` (`aykc2whw`) Helm chartba került csomagolásra. Minden kulcsfontosságú paraméter (Python image/replikák/erőforrások/port, HPA min/max/CPU target, Nginx image/replikák/NodePort/erőforrások/cím, Load-generator replikák/erőforrások/ConfigMap értékek) a `helm/webapp/values.yaml` fájlból konfigurálható a template-ek módosítása nélkül.

- A `nginx-deployment.yaml` és a `load-generator-deployment.yaml` template-ek `checksum/config` annotációt tartalmaznak, így a `values.yaml` módosítása után a `helm upgrade` automatikusan újraindítja a megfelelő Podot.
- A `python-deployment.yaml` template a `replicas` mezőt `{{- if .Release.IsInstall }}` feltétellel állítja be, így első telepítéskor létrehozza a 2 kezdeti replikát, míg `upgrade` során nem ütközik össze a HPA replikaszám-kezelésével. (Erre azért volt szükség, mert miután a HPA felskálázta a `python-backend` replikaszámot, átvette a .spec.replicas mező kezelését, és mikor a Helm upgrade-kor vissza akarta írni a replicas számát 2-re és leblokkolt és Errort dobott.)

### Használat (`deploy.sh` és Helm parancsok)

```bash
# Validálás és manifestek kirenderelése
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace aykc2w

# Telepítés vagy frissítés (upgrade) egyetlen paranccsal (Git Bash / Linux)
./deploy.sh

# Eltávolítás
helm uninstall webapp -n aykc2w
```

### Mi történik `helm uninstall` esetén?
A `helm uninstall webapp -n aykc2w` parancs eltávolítja a chart által létrehozott összes alkalmazás-erőforrást. **Maga az `aykc2w` namespace viszont megmarad `Active` állapotban**, mert a helm és biztonsági okból nem törli. Ennek köszönhetően az alkalmazás a `./deploy.sh` futtatásával újratelepíthető.

---

## 10. Teszteredmények (Test Results)

### Képernyőképek és terminálkimenetek

#### 1. Működő Nginx frontend
![Nginx frontend](./weboldal.png)

#### 2. Kommunikáció a Python backenddel és több különböző `hostname` (`/api/message`, 6× `/api/info`, `/api/compute`)
![Backend teszt](./backend_test.png)

#### 3. Futó Podok, erőforrás-fogyasztás (`kubectl top pods`) és load-generator logok
![Erőforrások és logok](./resources.png)

#### 4. Alacsony terhelés (2 replika, `24%/50%`)
![Alacsony terhelés](./low_load.png)

#### 5. Közepes terhelés (ConfigMap módosítás, növekvő CPU)
![Közepes terhelés](./medium_load.png)

#### 6. Magas terhelés és HPA felskálázás
![Magas terhelés és HPA felskálázás](./high_load.png)

#### 7. HPA leskálázás vissza 2 replikára
![HPA leskálázás](./scaledown.png)

#### 8. Hibatűrés – Python backend Pod törlése és automatikus helyreállása
![Python Pod recovery](./python_backend_recovery.png)

#### 9. Hibatűrés – Nginx frontend Pod törlése és automatikus helyreállása
![Nginx Pod recovery](./nginx_frontend_recovery.png)

#### 10. Nginx ConfigMap frissítése (HTML módosítás új image nélkül)
![Nginx frissítés](./nginx_updated.png)

#### 11. Python alkalmazás frissítése `1.0` → `2.0` (Rolling update)
![Python rolling update](./python_updated.png)

#### 12. Helm validálás (`helm lint` és `helm template`)
![Helm validálás](./helm_validalas.png)

#### 13. Helm telepítés (`./deploy.sh`)
![Helm telepítés](./helm_telepites.png)

#### 14. Helm release vizsgálata (`helm list`, `helm status`, `helm get values`)
![Helm vizsgálat](./helm_vizsgalat.png)

#### 15. Helm konfiguráció frissítés és upgrade (`requestInterval: 1 → 5`)
![Helm upgrade](./helm_upgrade.png)

#### 16. Helm eltávolítás (`helm uninstall`), namespace megmaradása és újratelepítés
![Helm uninstall és reinstall](./helm_uninstall_reinstall.png)
