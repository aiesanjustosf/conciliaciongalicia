"""Persistencia OPCIONAL externa en PostgreSQL. Sin secretos: uso temporal en sesión.

Nunca escribe información bancaria ni los Excel al repositorio GitHub.
"""
from __future__ import annotations

from datetime import datetime, timezone
import pandas as pd


def url_configurada() -> str:
    try:
        import streamlit as st
        return str(st.secrets.get("DATABASE_URL", "")).strip()
    except Exception:
        # Ausencia de secrets.toml en instalaciones nuevas no bloquea la app.
        return ""


def configurada() -> bool:
    return bool(url_configurada())


def _conexion():
    import psycopg
    url = url_configurada()
    if not url:
        raise RuntimeError("No hay DATABASE_URL configurada en Streamlit Secrets")
    return psycopg.connect(url, connect_timeout=12)


def _esquema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS aie_clientes_sigma (
        codigo VARCHAR(20) PRIMARY KEY,
        nombre TEXT NOT NULL,
        cuit VARCHAR(11) NOT NULL DEFAULT '',
        comercio TEXT NOT NULL DEFAULT '',
        fila_sigma INTEGER,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    con.execute("""CREATE TABLE IF NOT EXISTS aie_relaciones_pagadores (
        cuit_pagador VARCHAR(11) NOT NULL,
        codigo_cliente VARCHAR(20) NOT NULL,
        creado TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        origen TEXT NOT NULL DEFAULT 'Confirmación manual',
        PRIMARY KEY(cuit_pagador, codigo_cliente)
    )""")


def guardar_padron(padron: pd.DataFrame) -> int:
    # Solo se guarda desde la acción explícita del operador.
    filas = [(str(r.codigo), str(r.nombre), str(r.cuit), str(r.comercio), int(r.fila_sigma))
             for r in padron.itertuples(index=False)]
    if len({r[0] for r in filas}) != len(filas):
        raise ValueError("El padrón SIGMA contiene códigos repetidos: corregilos antes de guardar.")
    with _conexion() as con:
        _esquema(con)
        # Reflejar la última importación completa sin mantener clientes que ya no figuren.
        con.execute("DELETE FROM aie_clientes_sigma")
        with con.cursor() as cur:
            cur.executemany("""INSERT INTO aie_clientes_sigma
                (codigo,nombre,cuit,comercio,fila_sigma) VALUES (%s,%s,%s,%s,%s)""", filas)
    return len(filas)


def cargar_padron() -> pd.DataFrame:
    from clientes_sigma import cuit_valido
    with _conexion() as con:
        _esquema(con)
        rows = con.execute("SELECT codigo,nombre,cuit,comercio,fila_sigma FROM aie_clientes_sigma ORDER BY codigo").fetchall()
    df = pd.DataFrame(rows, columns=["codigo", "nombre", "cuit", "comercio", "fila_sigma"])
    if df.empty:
        return df
    df["cuit_valido"] = df.cuit.map(cuit_valido)
    multi = df.loc[df.cuit_valido].groupby("cuit").codigo.nunique()
    df["estado"] = "CUIT válido único"
    df.loc[df.cuit == "", "estado"] = "Sin CUIT"
    df.loc[(df.cuit != "") & ~df.cuit_valido, "estado"] = "CUIT inválido"
    df.loc[df.cuit.map(multi).fillna(0).gt(1), "estado"] = "CUIT compartido por varias cuentas"
    return df


def guardar_relacion(cuit_pagador: str, codigo_cliente: str) -> None:
    from clientes_sigma import cuit_valido, codigo_cliente as normalizar_codigo
    codigo_cliente = normalizar_codigo(codigo_cliente)
    if not cuit_valido(cuit_pagador) or not codigo_cliente:
        raise ValueError("El CUIT pagador o el código SIGMA no son válidos.")
    with _conexion() as con:
        _esquema(con)
        con.execute("""INSERT INTO aie_relaciones_pagadores(cuit_pagador,codigo_cliente)
            VALUES (%s,%s) ON CONFLICT DO NOTHING""", (cuit_pagador, codigo_cliente))


def cargar_relaciones() -> list[dict]:
    with _conexion() as con:
        _esquema(con)
        rows = con.execute("SELECT cuit_pagador,codigo_cliente,origen FROM aie_relaciones_pagadores").fetchall()
    return [dict(zip(("cuit_pagador", "codigo_cliente", "origen"), r)) for r in rows]
