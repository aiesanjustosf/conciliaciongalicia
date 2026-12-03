"""Padrón SIGMA: identificación conservadora por CUIT y código de cuenta.

No asigna automáticamente pagadores que transfieren por terceros.
"""
from __future__ import annotations

from collections import defaultdict
from io import BytesIO
import re

import pandas as pd

from lectores import ArchivoInvalido, _abrir_tabla
from observaciones_cliente import construir_indice, identificar_observacion


def codigo_cliente(valor: object) -> str:
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return ""
    s = str(valor).strip()
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    if not re.fullmatch(r"\d{1,12}", s):
        return ""
    return s.zfill(6)


def codigo_del_mayor(valor: object) -> str:
    if valor is None or pd.isna(valor):
        return ""
    texto = str(valor).strip()
    m = re.match(r"^(\d{1,12})(?=\s*[-–—]|\s*$)", texto)
    return codigo_cliente(m.group(1)) if m else ""


def limpiar_cuit(valor: object) -> str:
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return ""
    s = str(valor).strip()
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    return re.sub(r"\D", "", s)


def cuit_valido(valor: object) -> bool:
    s = limpiar_cuit(valor)
    if len(s) != 11 or len(set(s)) == 1 or s[:2] not in {"20", "23", "24", "27", "30", "33", "34"}:
        return False
    ponderadores = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    residuo = 11 - (sum(int(x) * p for x, p in zip(s[:10], ponderadores)) % 11)
    verificador = 0 if residuo == 11 else residuo
    return verificador <= 9 and int(s[-1]) == verificador


def leer_sigma(datos: bytes) -> pd.DataFrame:
    """Lee el formato real de Listado de Clientes. Activos (fila 2, hoja Hoja1).

    Conserva ceros a la izquierda y nunca altera el archivo original.
    """
    tabla, _ = _abrir_tabla(datos, {"cuenta", "nombre", "cuit"}, "Listado de clientes SIGMA")
    campos = {str(c).strip().lower(): c for c in tabla.columns}
    if tabla.empty:
        raise ArchivoInvalido("El listado SIGMA no contiene clientes.")
    registros = pd.DataFrame({
        "codigo": tabla[campos["cuenta"]].map(codigo_cliente),
        "nombre": tabla[campos["nombre"]].fillna("").astype(str).str.strip(),
        "cuit": tabla[campos["cuit"]].map(limpiar_cuit),
        "comercio": tabla[campos.get("comercio")].fillna("").astype(str).str.strip() if "comercio" in campos else "",
        "fila_sigma": tabla["fila_excel"].astype(int),
    })
    if (registros["codigo"] == "").any():
        muestras = registros.loc[registros.codigo == "", "fila_sigma"].head(5).tolist()
        raise ArchivoInvalido(f"Listado SIGMA: códigos vacíos o incorrectos en filas {muestras}.")
    registros["cuit_valido"] = registros["cuit"].map(cuit_valido)
    repetidos_codigo = registros["codigo"].duplicated(keep=False)
    m = registros.loc[registros.cuit_valido].groupby("cuit")["codigo"].nunique()
    cuit_compartido = registros["cuit"].map(m).fillna(0).astype(int) > 1
    registros["estado"] = "CUIT válido único"
    registros.loc[registros["cuit"] == "", "estado"] = "Sin CUIT"
    registros.loc[(registros["cuit"] != "") & ~registros["cuit_valido"], "estado"] = "CUIT inválido"
    registros.loc[cuit_compartido, "estado"] = "CUIT compartido por varias cuentas"
    registros.loc[repetidos_codigo, "estado"] = "Código de cuenta repetido"
    return registros.reset_index(drop=True)


def resumen_sigma(padron: pd.DataFrame) -> dict:
    validos = padron.loc[padron["cuit_valido"]]
    compartidos = validos.groupby("cuit")["codigo"].nunique()
    return {
        "registros": int(len(padron)),
        "codigos": int(padron.codigo.nunique()),
        "cuit_validos": int(padron.cuit_valido.sum()),
        "cuit_compartidos": int((compartidos > 1).sum()),
        "cuit_invalidos": int(((padron.cuit != "") & ~padron.cuit_valido).sum()),
        "sin_cuit": int((padron.cuit == "").sum()),
        "codigos_repetidos": int(padron.codigo.duplicated(keep=False).sum()),
    }


def enriquecer_movimientos(mayor: pd.DataFrame, banco: pd.DataFrame, padron: pd.DataFrame,
                           relaciones: list[dict] | None = None,
                           confirmaciones_observacion: dict[str, str] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Enriquece ambos movimientos sin cambiar sus importes, fechas ni IDs.

    CUIT compartido y códigos duplicados quedan ambiguos: nunca se usan para auto-conciliar.
    Relaciones aprendidas solo sirven como SUGERENCIA, jamás como autorización automática.
    """
    mayor, banco = mayor.copy(), banco.copy()
    por_codigo: dict[str, list[dict]] = defaultdict(list)
    por_cuit: dict[str, set[str]] = defaultdict(set)
    for r in padron.to_dict("records"):
        por_codigo[r["codigo"]].append(r)
        if r["cuit_valido"]:
            por_cuit[r["cuit"]].add(r["codigo"])

    indice_obs = construir_indice(padron)
    confirmaciones_observacion = confirmaciones_observacion or {}
    for i, m in mayor.iterrows():
        code = m.get("cuenta_codigo", "") or codigo_del_mayor(m.get("Cuenta Asociada", ""))
        mayor.at[i, "cuenta_codigo"] = code
        records = por_codigo.get(code, [])
        if not code:
            status, nombre, cuit = "Sin código de cliente", "", ""
        elif not records:
            status, nombre, cuit = "Código ausente en SIGMA", "", ""
        elif len(records) != 1:
            status, nombre, cuit = "Código duplicado en SIGMA", "", ""
        else:
            r = records[0]
            status, nombre, cuit = "Identificado", r["nombre"], r["cuit"] if r["cuit_valido"] else ""
        fuente = "Cuenta Asociada" if status == "Identificado" else ""
        sugerido_codigo, sugerido_nombre, sugerido_motivo = "", "", ""
        if not code and not str(m.get("cuenta_nombre", "") or "").strip():
            hallazgo = identificar_observacion(m.to_dict(), indice_obs)
            if hallazgo["estado"] == "Identificado por observación":
                code, nombre = hallazgo["codigo"], hallazgo["nombre"]
                r = por_codigo[code][0]
                cuit = r["cuit"] if r["cuit_valido"] else ""
                status, fuente = "Identificado", "Observación (apellido único)"
            elif hallazgo["estado"] == "Observación para revisar":
                sugerido_codigo, sugerido_nombre = hallazgo["codigo"], hallazgo["nombre"]
                sugerido_motivo = hallazgo["motivo"]
                if str(confirmaciones_observacion.get(str(m["id"]), "")) == sugerido_codigo:
                    code, nombre = sugerido_codigo, sugerido_nombre
                    r = por_codigo[code][0]
                    cuit = r["cuit"] if r["cuit_valido"] else ""
                    status, fuente = "Identificado", "Observación validada manualmente"
                else:
                    status = "Observación para revisar"
            elif hallazgo["estado"] == "Observación ambigua":
                status = "Observación ambigua"
                sugerido_motivo = hallazgo["motivo"]
        mayor.at[i, "sigma_estado_mayor"] = status
        mayor.at[i, "sigma_codigo_mayor"] = code if status == "Identificado" else ""
        mayor.at[i, "sigma_nombre_mayor"] = nombre
        mayor.at[i, "sigma_cuit_mayor"] = cuit
        mayor.at[i, "sigma_fuente_mayor"] = fuente
        mayor.at[i, "sigma_codigo_sugerido_mayor"] = sugerido_codigo
        mayor.at[i, "sigma_nombre_sugerido_mayor"] = sugerido_nombre
        mayor.at[i, "sigma_motivo_sugerencia_mayor"] = sugerido_motivo

    sugerencias: dict[str, set[str]] = defaultdict(set)
    for r in relaciones or []:
        cuit = limpiar_cuit(r.get("cuit_pagador", ""))
        code = codigo_cliente(r.get("codigo_cliente", ""))
        if cuit_valido(cuit) and code and code in por_codigo:
            sugerencias[cuit].add(code)

    for i, b in banco.iterrows():
        taxid = limpiar_cuit(b.get("cuit", ""))
        bank_codes = por_cuit.get(taxid, set())
        if not taxid:
            status, code, name = "Sin CUIT", "", ""
        elif not cuit_valido(taxid):
            status, code, name = "CUIT inválido", "", ""
        elif not bank_codes:
            status, code, name = "CUIT no encontrado en SIGMA", "", ""
        elif len(bank_codes) > 1:
            status, code, name = "CUIT compartido por varias cuentas", "", ""
        else:
            code = next(iter(bank_codes))
            records = por_codigo.get(code, [])
            if len(records) != 1:
                status, code, name = "Código duplicado en SIGMA", "", ""
            else:
                status, name = "Identificado", records[0]["nombre"]
        banco.at[i, "sigma_estado_banco"] = status
        banco.at[i, "sigma_codigo_banco"] = code
        banco.at[i, "sigma_nombre_banco"] = name
        banco.at[i, "sigma_sugerencia"] = ", ".join(sorted(sugerencias.get(taxid, set())))
        banco.at[i, "sigma_habilitado"] = True
    return mayor, banco


def leer_relaciones_csv(datos: bytes) -> list[dict]:
    """Restaura asociaciones confirmadas desde un CSV exportado por la propia V2."""
    try:
        tabla = pd.read_csv(BytesIO(datos), encoding="utf-8-sig", sep=None,
                            engine="python", dtype=str, keep_default_na=False)
    except Exception as exc:
        raise ArchivoInvalido(f"No se pudo leer el CSV de relaciones: {exc}") from exc
    tabla.columns = [str(c).strip().lower() for c in tabla.columns]
    if not {"cuit_pagador", "codigo_cliente"}.issubset(tabla.columns):
        raise ArchivoInvalido("El CSV de relaciones requiere cuit_pagador y codigo_cliente.")
    if len(tabla) > 50000:
        raise ArchivoInvalido("Demasiadas relaciones: máximo 50.000.")
    salida, vistos = [], set()
    for r in tabla.to_dict("records"):
        cuit = limpiar_cuit(r.get("cuit_pagador", ""))
        codigo = codigo_cliente(r.get("codigo_cliente", ""))
        if not cuit_valido(cuit) or not codigo or (cuit, codigo) in vistos:
            continue
        salida.append({"cuit_pagador": cuit, "codigo_cliente": codigo,
                       "origen": str(r.get("origen", "Importado desde CSV"))[:100]})
        vistos.add((cuit, codigo))
    return salida
