# CASA-DESPIECE-TEST-001
## Vivienda patrón de una planta para validación de DESPIECE

**ESTADO: MODELO SINTÉTICO DE VALIDACIÓN. NO APTO PARA CONSTRUCCIÓN.**

La vivienda respeta el orden solicitado: sala-comedor-cocina amplia al entrar; baño social; habitación 3; habitación 2; habitación principal con baño privado; y zona de ropas al fondo.

### Geometría de referencia
- Huella conceptual: 7.20 m x 21.60 m (155.52 m²).
- Lote hipotético de referencia: 8.00 m x 24.00 m.
- Un solo piso.
- Retícula estructural de ensayo: 3.60 m entre ejes.
- Altura estructural ilustrativa: 3.00 m.

### Contenido
- `01_ARQUITECTURA/`: planta arquitectónica DXF en metros y PNG.
- `02_ESTRUCTURA/`: retícula estructural y fundaciones en DXF milimétrico, más detalles típicos ilustrativos.
- `03_DESPIECE/`: cartilla maestra XLSX, barras por elemento y datos JSON/CSV de verdad-terreno.
- `04_FABRICACION/`: resumen sintético de materiales y optimización preliminar.
- `05_VALIDACION/`: criterios de aceptación, casos de prueba y manifiesto.
- `06_VARIANTES_UNIDADES/`: geometría de prueba equivalente en mm, cm, m, pulgadas y sin unidad declarada.

### Advertencia técnica
Las secciones, diámetros, separaciones, cantidades y longitudes de refuerzo incluidas aquí son **datos sintéticos controlados**, creados para probar importación, normalización, asociación, trazabilidad, comparación, cartilla y optimización. No son un diseño estructural calculado. No hay estudio de suelos, cargas, análisis sísmico, diseño de cimentación, memorias, firma ni aprobación profesional. No se debe construir ni fabricar con estos datos.

### Uso recomendado en DESPIECE
1. Importar `planta_arquitectonica_m.dxf`.
2. Importar `planta_estructural_mm.dxf`.
3. Comparar entidades y unidades con `gold_truth_elements.csv`.
4. Cargar `cartilla_maestra.xlsx` o `cartilla_maestra.csv`.
5. Comparar las asociaciones con `gold_truth_element_bars.csv`.
6. Ejecutar variantes de unidades y los casos de `05_VALIDACION/casos_prueba.json`.
7. Registrar diferencias sin asumir equivalencias ni aceptar longitudes ambiguas.

### Regla de oro
La cartilla patrón es un oráculo de prueba. El hecho de que el paquete contenga un resultado esperado no autoriza a DESPIECE a inferirlo cuando el plano fuente no aporta evidencia suficiente.
