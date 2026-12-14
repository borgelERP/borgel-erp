# Borgel ERP

Frappe Custom App für Borgel auf Basis von ERPNext v16. Keine Änderungen am Frappe- oder ERPNext-Core.

## Phase 1 (Stand 14.12.2026)

| Funktion | Umsetzung |
| --- | --- |
| Kostengruppen (DE/EN-Bezeichnung, Kostenart, Zuschlag, Standardlieferanten) | DocType `Borgel Cost Group` |
| Ordnungszahl (OZ), Kostengruppe, Langtext-Schalter auf allen Positionen von Angebot bis Bestellung | Custom Fields (Fixtures) |
| Angebotsanfragen aus dem Kundenauftrag, eine je Kostengruppe | `purchasing.make_rfqs_from_sales_order`, Button im Auftrag |
| Preisspiegel mit Bestpreis je Position und Gesamt | Script Report `Borgel Price Comparison` |
| Beauftragung: Bestellung aus gewähltem Lieferantenangebot | `purchasing.award_supplier_quotation` |
| Kalkulationsnummer im Angebot (KALK-JJJJ-####), Projektnummer bei Auftrag, verknüpft | `borgel_erp/numbering.py`, doc_events |
| Oberfläche DE/EN je Benutzer, Dokumente DE/EN je Kunde/Lieferant (Sprache Pflichtfeld) | `_()`/`__()`, `locale/de.po`, Property Setter |
| Theme (ruhig, monochrom, Zahlen zuerst) | `public/css/borgel_theme.css` (nur CSS-Variablen) |
| Arbeitsbereich „Borgel Einkauf" | Workspace |
| Mustergesellschaft „Muster Fassadenbau GmbH" mit Musterdaten | `borgel_einkauf/demo.py` (nie auf Produktion) |

## Installation

```bash
bench get-app <repo-url> && bench --site <site> install-app borgel_erp
bench --site <staging-site> execute borgel_erp.borgel_einkauf.demo.create   # optional, nur Staging
```

## Tests

```bash
bench --site <staging-site> set-config allow_tests true
bench --site <staging-site> run-tests --module borgel_erp.borgel_einkauf.test_purchasing
bench --site <staging-site> run-tests --module borgel_erp.borgel_erp.test_numbering
```

Reihenfolge für Produktion: Tests auf Staging grün, dann `bench --site <prod> migrate`.

## Übersetzungen

Quelltexte sind Englisch, Deutsch steht in `borgel_erp/locale/de.po`.
Neue Texte: `bench generate-pot-file --app borgel_erp && bench update-po-files --app borgel_erp --locale de`, übersetzen, `bench compile-po-to-mo --app borgel_erp`.
