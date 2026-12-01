#!/usr/bin/env bash
# Carga los datos reales (SSA + calendario académico UMSA 2026, Res. H.C.U. N.º 500/2025).
cd "$(dirname "$0")"
PY="${PY:-.venv/bin/python}"
exec "$PY" scripts/cargar_reales.py \
  --gestion "II/2026" --inicio 2026-08-03 --fin 2026-12-18 \
  --gestion-anterior "I/2026" --inicio-anterior 2026-02-02 --fin-anterior 2026-06-20 \
  --capacidad-provisional 55 "$@"
