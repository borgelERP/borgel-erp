# Staging auf Azure

| Ressource | Wert |
| --- | --- |
| Ressourcengruppe | `rg-borgel-erp-staging` |
| Region | Germany West Central |
| VM | Ubuntu 24.04 LTS, Standard_B2as_v2 (2 vCPU, 8 GB), 64 GB Standard SSD, Dauerbetrieb |
| Zugang | Ports 80/443 offen, SSH geschlossen; Administration über „Befehl ausführen" im Portal |

1. `01-base.sh` als root ausführen (Pakete, Benutzer `frappe`, Deploy-Key).
2. Den ausgegebenen öffentlichen Schlüssel als **Read-only Deploy Key** im Repository hinterlegen.
3. `SITE=<dns-name> bash 02-app.sh` ausführen: Bench, ERPNext v16, Borgel-App, Tests, erst danach `migrate`, Mustergesellschaft, nginx.

Passwörter erzeugt Schritt 1 zufällig und legt sie nur auf der VM ab: `/root/borgel-staging-secrets`.
