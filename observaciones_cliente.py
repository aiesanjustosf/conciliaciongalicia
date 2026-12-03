"""Identificación conservadora de asientos CCPC / CHESS por observación.

No cruza importes ni fechas. La detección de un apellido identifica la cuenta
únicamente para el tablero agregado de clientes; no valida movimientos 1:1.
Un parecido ortográfico solo genera una SUGERENCIA revisable.
"""
from __future__ import annotations

from collections import defaultdict
from difflib import SequenceMatcher
import re

from lectores import limpiar_texto


EXCLUIDAS = {
    "SOCIEDAD", "EMPRESA", "ARGENTINA", "SERVICIOS", "COMERCIAL", "ASOCIACION", "CLIENTE",
    "TRANSPORTE", "COOPERATIVA", "DISTRIBUIDORA", "ALMACEN", "NEGOCIOS", "GRUPO", "INVERSIONES",
    "SOLUCIONES", "GENERAL", "COLECTIVA", "NUEVA", "NUEVO", "SANTA", "MARIA",
}
RUIDO_OBS = {"TRANSF", "TRANSFER", "TRANSFERENCIA", "TRF", "PASE", "ASIENTO", "CHESS", "CHES", "BANCO", "GALICIA", "DE", "DEL", "LA", "EL", "POR", "AL", "CTA", "CCPC", "CON", "PAGO", "RECIBIDO"}


def es_asiento_chess(movimiento: dict) -> bool:
    """Alcance específico: asiento CCPC o CHESS de transferencia (sin cuenta asociada)."""
    comp = limpiar_texto(movimiento.get("comprobante", ""))
    concepto = limpiar_texto(movimiento.get("concepto", ""))
    obs = limpiar_texto(movimiento.get("observacion", ""))
    if not obs or not re.search(r"\b(TRANSF|TRANSFER|TRANSFERENCIA|TRF)\b", obs):
        return False
    return "CCPC" in comp.split() or "CHESS" in concepto.split()


def construir_indice(padron):
    """Apellido inicial -> cuentas. Los códigos duplicados no se consideran."""
    por_codigo = defaultdict(list)
    for r in padron.to_dict("records"):
        por_codigo[str(r.get("codigo", ""))].append(r)
    indice = defaultdict(list)
    for codigo, registros in por_codigo.items():
        if len(registros) != 1:
            continue
        r = registros[0]
        nombre = limpiar_texto(r.get("nombre", ""))
        partes = nombre.split()
        if not partes:
            continue
        apellido = partes[0]
        if len(apellido) < 5 or apellido in EXCLUIDAS or not apellido.isalpha():
            continue
        indice[apellido].append({"codigo": codigo, "nombre": str(r["nombre"]), "tokens": set(partes)})
    return indice


def _distancia_uno(a: str, b: str) -> bool:
    """Levenshtein <=1; solo se utiliza para sugerencias, jamás para asignación directa."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    corta, larga = sorted((a, b), key=len)
    for i in range(len(larga)):
        if larga[:i] + larga[i+1:] == corta:
            return True
    return False


def identificar_observacion(movimiento: dict, indice: dict) -> dict:
    """Devuelve estado, código y candidato sin asumir que un parecido es identidad."""
    vacio = {"estado": "Sin coincidencia por observación", "codigo": "", "nombre": "", "motivo": ""}
    if not es_asiento_chess(movimiento):
        return vacio
    obs = limpiar_texto(movimiento.get("observacion", ""))
    palabras = {p for p in obs.split() if len(p) >= 5 and p.isalpha() and p not in RUIDO_OBS}
    if not palabras:
        return vacio

    candidatos = {}
    for apellido, registros in indice.items():
        if apellido not in palabras:
            continue
        for r in registros:
            # En apellidos repetidos, nombre adicional en observación distingue al titular.
            coinciden = len((r["tokens"] - {apellido}) & palabras)
            candidatos[r["codigo"]] = (r, coinciden)
    if candidatos:
        mejor = max(v[1] for v in candidatos.values())
        ganadores = [v[0] for v in candidatos.values() if v[1] == mejor]
        if len(ganadores) == 1:
            r = ganadores[0]
            return {"estado": "Identificado por observación", "codigo": r["codigo"],
                    "nombre": r["nombre"], "motivo": "Apellido SIGMA exacto y unívoco en la observación"}
        return {"estado": "Observación ambigua", "codigo": "", "nombre": "",
                "motivo": f"{len(ganadores)} posibles clientes SIGMA con el mismo apellido"}

    # Solo sugerencias por un error menor de escritura. Nunca asignar automáticamente.
    candidatos_fuzzy = {}
    for palabra in palabras:
        if len(palabra) < 7:
            continue
        for apellido, registros in indice.items():
            if len(apellido) < 7 or palabra[:4] != apellido[:4] or not _distancia_uno(palabra, apellido):
                continue
            if SequenceMatcher(None, palabra, apellido).ratio() < .84:
                continue
            for r in registros:
                candidatos_fuzzy[r["codigo"]] = (r, palabra, apellido)
    if len(candidatos_fuzzy) == 1:
        r, texto, apellido = next(iter(candidatos_fuzzy.values()))
        return {"estado": "Observación para revisar", "codigo": r["codigo"],
                "nombre": r["nombre"], "motivo": f"Nombre aproximado: {texto} → {apellido}"}
    if candidatos_fuzzy:
        return {"estado": "Observación ambigua", "codigo": "", "nombre": "",
                "motivo": f"{len(candidatos_fuzzy)} posibles apellidos parecidos; no se asignó cliente"}
    return vacio
