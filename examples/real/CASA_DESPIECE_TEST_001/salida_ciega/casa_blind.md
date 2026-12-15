# CASA_DESPIECE_TEST_001 — corrida ciega (2026-12-15T04:49:29+00:00)

Versión 0.1.0. Commit fdf38505fcd042b4cb09ccf20774067e75329cd1. Python 3.12.3.
Originales intactos: True.

Elementos en planta: 86/86 (ids idénticos: True).
Barras del programa 0 frente a verdad-terreno 2329.
Kilogramos del programa 0 frente a 2602.778. Los planos no traen el acero de la cartilla; no se completa la cifra.
Marcas reconocidas en el detalle: ['M001', 'M002', 'M003', 'M004', 'M005'] de ['M001', 'M002', 'M003', 'M004', 'M005', 'M006', 'M007'].

| Caso | Resultado | Evidencia | Causa |
|---|---|---|---|
| UT-01 | PASS | test_units_mm.dxf: [5800.0] mm (mm) |  |
| UT-02 | PASS | test_units_cm.dxf: [5800.0] mm (cm) |  |
| UT-03 | PASS | test_units_m.dxf: [5800.0] mm (m) |  |
| UT-04 | PASS | test_units_in.dxf: [5800.0] mm (inches) |  |
| UT-05 | PASS | {'unit': 'unitless', 'reliable': False, 'line_mm': []} |  |
| AS-01 | PASS | {'element_id': 'V-9', 'length_source': 'candidate', 'length_link': 'candidate', 'adopted_length_m': None, 'needs_review': True} |  |
| AS-02 | PASS | {'element_id': 'V-9', 'length_source': 'ambiguous', 'length_link': 'none', 'adopted_length_m': None, 'needs_review': True} |  |
| AS-03 | PASS | {'element_id': 'V-9', 'length_source': 'geometry', 'length_link': 'linked', 'adopted_length_m': 5.8, 'needs_review': True} |  |
| TR-01 | PASS | {'ok': True, 'marks': 7, 'bars': 2329, 'kg': 2601.12, 'review': ['M002', 'M004']} |  |
| TR-02 | N/A | sin fixture de cartilla histórica aprobada en el expediente | cubierto por las pruebas de sello del proyecto |
