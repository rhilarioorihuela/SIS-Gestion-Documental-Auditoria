# Arquitectura

El navegador sirve React y TypeScript compilados por Vite. Usa Tailwind para la base de estilos y CSS para los componentes. Nginx entrega los recursos estáticos y reenvía `/api/` al backend de FastAPI. El origen único evita requerir CORS para el flujo previsto.

```mermaid
flowchart LR
    U[Navegador] --> N[Nginx y React]
    N --> A[FastAPI]
    A --> P[(PostgreSQL 17 y pgvector)]
    A --> R[(Redis)]
    R --> W[Celery]
    W --> P
    A --> S[(Originales sintéticos)]
    W --> S
    W --> T[Tesseract, PyMuPDF y parsers Office]
```

La API gestiona autorización, plazos y transacciones. Celery se ocupa de la extracción, con una sola ejecución concurrente, límite de memoria y tiempo por tarea. Redis transporta mensajes. PostgreSQL conserva trabajos, resultados e historial. El flujo registra el trabajo antes de publicar, y permite reintentar en caso de caída del broker.

PostgreSQL aloja tanto FTS como pgvector. Las búsquedas con texto y metadatos operan localmente. El contrato de recuperación híbrida fusiona los rankings FTS y de coseno con RRF cuando hay vectores compatibles. El ranking exacto permite establecer una línea base para decidir si se necesita un índice ANN.

Cada auditoría tiene una membresía independiente. La API aplica membresía antes de fijar el contexto de auditoría. El worker lleva el identificador en el trabajo y fija el contexto en cada transacción. La base de datos aplica RLS y claves foráneas compuestas. Las migraciones y el seed usan un rol distinto.

## Plan de entrega

1. Verificar una vertical de auditoría, oficio, cargo, entregas, numerales y matriz.
2. Probar importación histórica con hojas sintéticas y verificar el aislamiento.
3. Extender la vertical a originales locales, extracción, búsqueda, citas y exportación.
4. Dejar contratos de proveedores externos y medir límites antes de conectar un piloto institucional.
