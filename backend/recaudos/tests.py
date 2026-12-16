"""Pruebas de recaudos de fiducia: lectura de archivos, cruce con IngeMAX y Excel de carga.

Todos los datos son inventados; IngeMAX se simula.
"""
import io
import zipfile
from datetime import datetime
from unittest import mock

import openpyxl
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase

from proyectos.models import ProyectoConfig
from usuarios.models import Usuario

from .lectores import ArchivoInvalido, leer
from .models import ConceptoFiducia, PagoFiducia


# ---------------------------------------------------------------------------
# Archivos de prueba
# ---------------------------------------------------------------------------

def excel_alianza(filas, fecha="20/01/2026"):
    """Excel con el formato de Alianza. filas: (encargo, cod, transaccion, aporte, comprobante)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([])
    ws.append([None, None, None, None, "Movimientos Negocios"])
    ws.append(["PROYECTO: 9999", None, None, "FECHA INICIAL: 2026-01-20", None, None, "FECHA FINAL: 2026-01-20"])
    ws.append(["ENCARGO", None, "IDENTIFICACION", None, "TITULAR", None, None, "FECHA", None,
               "NUMERO_COMPROBANTE", "APORTES", "RETIROS", "COD_CONCEPTO", "TRANSACCION", "LEGALIZADO", "CONCEPTO"])
    for enc, cod, tx, aporte, comp in filas:
        ws.append([enc, None, 1000, None, "CLIENTE PRUEBA", None, None, fecha, None, comp, aporte, 0, cod, tx,
                   "SI", "RECAUDO REFE: %s" % enc])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def txt_davivienda(bloques, fecha="20-ENE-26", total_ok=True, estado="Confirmado"):
    """TXT 2x63 de Davivienda. bloques: {(codigo, nombre): [(encargo, valor), ...]}."""
    lineas = ["", f"Fecha:;{fecha}", "Ciudad:;11001;BOGOTA D.C.", "Proyecto:;2649;FIDEICOMISO PRUEBA", ""]
    for (cod, nom), pagos in bloques.items():
        lineas += [f"Transaccion:;{cod};{nom}",
                   "Nro Encargo;Nit Cliente;Nombre Cliente;Valor Transaccion;Estado;Nombre Estado"]
        for enc, v in pagos:
            lineas.append(f"{enc};1000;CLIENTE PRUEBA;{v:.2f}".replace(".", ",") + f";2;{estado}")
        tot = sum(v for _, v in pagos) + (0 if total_ok else 1)
        lineas += ["-" * 40, f";;TOTAL:;{tot:.2f}".replace(".", ","), ""]
    return "\r\n".join(lineas).encode("latin-1")


NOMBRE_TXT = "2x63_Mov_Monetario_900000000_20260120_2649.TXT"


def zip_con(nombre, datos):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("13x18_Rendicion_Ctas_900000000_20260120_2649.TXT", "otro reporte")
        z.writestr(nombre, datos)
    return buf.getvalue()


class LectoresTest(SimpleTestCase):
    def test_alianza_toma_solo_concepto_1_aportes(self):
        lect = leer(excel_alianza([
            ("10000000001", 1, "APORTES", 1_000_000, 501),
            ("10000000002", 717, "APORTE TRSLDO BARRIDO_MATRIZ", 5_000_000, 502),
            ("10000000003", 187, "APORTE TRSLD RENDIM (+) BARRIDO_MATRIZ", 120.5, 503),
        ]), "Alianza.xlsx")
        self.assertEqual(lect.fiducia, "alianza")
        self.assertEqual(lect.proyecto, "9999")
        self.assertEqual(len(lect.movimientos), 1)
        m = lect.movimientos[0]
        self.assertEqual((m.encargo, m.comprobante, str(m.fecha), int(m.valor)), ("10000000001", "501", "2026-01-20", 1_000_000))
        self.assertEqual(m.alertas, [])

    def test_alianza_alerta_si_concepto_y_transaccion_no_coinciden(self):
        lect = leer(excel_alianza([("10000000001", 1, "OTRA", 10, 1), ("10000000002", 5, "APORTES", 20, 2)]), "a.xlsx")
        self.assertEqual([m.alertas[0][0] for m in lect.movimientos], ["transaccion", "transaccion"])

    def test_excel_sin_columnas_de_alianza(self):
        wb = openpyxl.Workbook()
        wb.active.append(["otra", "cosa"])
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaises(ArchivoInvalido):
            leer(buf.getvalue(), "x.xlsx")

    def test_davivienda_lee_bloques_totales_y_comprobantes(self):
        lect = leer(txt_davivienda({("2", "INCREMENTO"): [("0602000000001111", 500_000)],
                                    ("201", "APORTE ZONA DE PAGOS"): [("0602000000002222", 1_000_000),
                                                                      ("0602000000002222", 300_000)]}), NOMBRE_TXT)
        self.assertEqual(lect.fiducia, "davivienda")
        self.assertEqual(str(lect.fecha_archivo), "2026-01-20")
        self.assertEqual(lect.total_archivo, lect.total_leido)
        self.assertEqual([m.comprobante for m in lect.movimientos],
                         ["111120-01-2026", "1222220-01-2026", "2222220-01-2026"])
        self.assertEqual([m.codigo for m in lect.movimientos], ["2", "201", "201"])

    def test_davivienda_desde_zip_y_avisos(self):
        lect = leer(zip_con(NOMBRE_TXT, txt_davivienda({("56", "INCREMENTO ENCARGO"): [("0602000000003333", 10)]},
                                                       total_ok=False, estado="Anulado")), "davivienda.zip")
        self.assertEqual(lect.nombre_archivo, NOMBRE_TXT)
        self.assertTrue(any("no cuadra" in a for a in lect.avisos))
        self.assertEqual(lect.movimientos[0].alertas[0][0], "estado")

    def test_formato_no_reconocido(self):
        with self.assertRaises(ArchivoInvalido):
            leer(b"hola", "pagos.pdf")
        with self.assertRaises(ArchivoInvalido):
            leer(b"hola", "otro.txt")


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

ENC_A, ENC_B, ENC_DOBLE = "10000000001", "10000000002", "10000000009"


def negocio(id_venta, encargo, recaudo=()):
    """Cuota de 1.000.000 el 05/01/2026; los pagos del 20/01 llegan 15 días tarde."""
    return {"id_venta": id_venta, "encargo_fiduciario": encargo, "inmueble": f"T1-{id_venta}",
            "proyecto_negocio": "Proyecto Prueba", "estado_negocio": "Vendido",
            "plan_pagos": [{"fecha_pp": "2026-01-05", "concepto": "Recursos Propios", "valor": 1_000_000},
                           {"fecha_pp": "2026-02-05", "concepto": "Recursos Propios", "valor": 1_000_000}],
            "recaudo": list(recaudo)}


NEGOCIOS = {
    99: [negocio(1, ENC_A), negocio(2, ENC_B, [{"fecha": "2026-01-20", "valor": 1_000_000, "concepto": "Recursos Propios"}]),
         negocio(3, ENC_DOBLE)],
    98: [negocio(4, "000" + ENC_DOBLE)],
}


class RecaudosApiTest(TestCase):
    def setUp(self):
        cache.clear()
        ProyectoConfig.objects.create(nombre="Proyecto Prueba", id_imx=99, tasa_cliente=0.01, dias_gracia=5)
        self.gerente = Usuario.objects.create_user("gerente1", password="x", rol="gerente")
        self.asesor = Usuario.objects.create_user("asesor1", password="x", rol="asesor")
        for nombre, fn in (("fetch_proyectos", lambda: [{"id": 99}, {"id": 98}]),
                           ("fetch_negocios", lambda pid: NEGOCIOS.get(pid, []))):
            p = mock.patch(f"imx_client.{nombre}", side_effect=fn)
            p.start()
            self.addCleanup(p.stop)
        self.client.force_login(self.gerente)

    def subir(self, datos, nombre="Alianza.xlsx", confirmar=False, esperado=200):
        r = self.client.post("/api/recaudos/archivos",
                             {"archivo": SimpleUploadedFile(nombre, datos), "confirmar": "true" if confirmar else "false"})
        self.assertEqual(r.status_code, esperado, r.content)
        return r.json()

    def pago(self, d, encargo):
        return next(p for p in d["pagos"] if p["encargo"] == encargo)

    def patch(self, pid, **datos):
        return self.client.patch(f"/api/recaudos/pagos/{pid}", datos, content_type="application/json")

    def test_solo_gerencia(self):
        self.client.force_login(self.asesor)
        self.assertEqual(self.client.get("/api/recaudos/archivos").status_code, 401)

    def test_cruce_alertas_interes_y_excel(self):
        d = self.subir(excel_alianza([(ENC_A, 1, "APORTES", 1_000_000, 11),
                                      ("19999999999", 1, "APORTES", 500_000, 12),
                                      (ENC_B, 1, "APORTES", 1_000_000, 13)]))
        a, sin, dup = self.pago(d, ENC_A), self.pago(d, "19999999999"), self.pago(d, ENC_B)
        # Pago normal: negocio por encargo, incluido, interés por 10 días de atraso (15 − 5 de gracia)
        self.assertEqual((a["id_venta"], a["decision"], a["alertas"]), (1, "incluir", []))
        self.assertAlmostEqual(a["interes"], 3333, delta=1)
        self.assertEqual(a["capital"] + a["interes"], 1_000_000)
        # Encargo inexistente: por decidir y no se puede incluir
        self.assertEqual(sin["decision"], "pendiente")
        self.assertIn("sin_negocio", [x["codigo"] for x in sin["alertas"]])
        self.assertEqual(self.patch(sin["id"], decision="incluir").status_code, 409)
        # Ya registrado en IngeMAX el mismo día y valor: posible duplicado, el usuario decide
        self.assertIn("ya_en_ingemax", [x["codigo"] for x in dup["alertas"]])
        self.assertEqual(dup["decision"], "pendiente")
        # Con pagos por decidir no se genera el Excel
        self.assertEqual(self.client.get(f"/api/recaudos/archivos/{d['id']}/excel?proyecto=99").status_code, 409)
        self.assertEqual(self.patch(sin["id"], decision="omitir").status_code, 200)
        self.assertEqual(self.patch(dup["id"], decision="incluir").status_code, 200)
        # El gerente corrige el interés de un pago
        self.assertEqual(self.patch(a["id"], interes=5000).status_code, 200)
        r = self.client.get(f"/api/recaudos/archivos/{d['id']}/excel?proyecto=99")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Alianza_Proyecto_Prueba_PAGOS.xlsx", r["Content-Disposition"])
        ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
        filas = list(ws.iter_rows(values_only=True))
        self.assertEqual(list(filas[0]), ["Número Encargo", "Cliente", "Nombre Cliente", "Valor", "Transacción",
                                          "Estado", "Nombre Estado", "Fecha", "Comprobante", "Concepto"])
        del_a = [f for f in filas[1:] if f[0] == ENC_A]
        self.assertEqual([(f[3], f[8], f[9]) for f in del_a], [(995_000, "11", "Aporte Apto"), (5_000, "11", "Intereses")])
        self.assertEqual(del_a[0][7], datetime(2026, 1, 20))
        self.assertNotIn("19999999999", [f[0] for f in filas])

    def test_interes_corregido_se_conserva_al_revalidar(self):
        d = self.subir(excel_alianza([(ENC_A, 1, "APORTES", 1_000_000, 11)]))
        a = self.pago(d, ENC_A)
        self.patch(a["id"], interes=0)
        d = self.client.post(f"/api/recaudos/archivos/{d['id']}/validar").json()
        a = self.pago(d, ENC_A)
        self.assertEqual((a["interes"], a["interes_editado"]), (0, True))
        self.assertGreater(a["interes_sugerido"], 0)

    def test_archivo_repetido_pregunta_y_marca_pagos_ya_cargados(self):
        datos = excel_alianza([(ENC_A, 1, "APORTES", 1_000_000, 11)])
        self.subir(datos)
        r = self.subir(datos, esperado=409)
        self.assertIn("ya se subió", r["detail"])
        d = self.subir(datos, confirmar=True)
        a = self.pago(d, ENC_A)
        self.assertIn("ya_cargado", [x["codigo"] for x in a["alertas"]])
        self.assertEqual(a["decision"], "pendiente")

    def test_encargo_en_varios_negocios_se_elige(self):
        d = self.subir(excel_alianza([(ENC_DOBLE, 1, "APORTES", 1_000_000, 21)]))
        p = self.pago(d, ENC_DOBLE)
        self.assertIn("varios_negocios", [x["codigo"] for x in p["alertas"]])
        self.assertEqual(len(p["opciones"]), 2)
        self.assertEqual(self.patch(p["id"], proyecto_imx=98, id_venta=4).status_code, 200)
        p = self.pago(self.client.get(f"/api/recaudos/archivos/{d['id']}").json(), ENC_DOBLE)
        self.assertEqual((p["id_venta"], p["decision"]), (4, "incluir"))
        self.assertIn("sin_tasas", [x["codigo"] for x in p["alertas"]])   # proyecto 98 sin tasas: sin sugerencia
        self.assertIsNone(p["interes_sugerido"])

    def test_codigo_sin_concepto_se_define_y_se_recuerda(self):
        d = self.subir(txt_davivienda({("77", "NUEVA TRANSACCION"): [("0" + ENC_A, 1_000_000)]}), NOMBRE_TXT)
        p = d["pagos"][0]
        self.assertEqual(p["id_venta"], 1)                        # encargo con ceros a la izquierda
        self.assertIn("sin_concepto", [x["codigo"] for x in p["alertas"]])
        self.assertEqual(self.patch(p["id"], decision="incluir").status_code, 409)
        self.assertEqual(self.patch(p["id"], concepto="Aporte Apto").status_code, 200)
        self.assertEqual(ConceptoFiducia.objects.get(fiducia="davivienda", codigo="77").concepto, "Aporte Apto")
        self.assertEqual(PagoFiducia.objects.get(id=p["id"]).decision, "incluir")

    def test_eliminar_solo_antes_de_generar(self):
        d = self.subir(excel_alianza([(ENC_A, 1, "APORTES", 1_000_000, 11)]))
        self.assertEqual(self.client.get(f"/api/recaudos/archivos/{d['id']}/excel?proyecto=99").status_code, 200)
        self.assertEqual(self.client.delete(f"/api/recaudos/archivos/{d['id']}").status_code, 409)
        d2 = self.subir(excel_alianza([(ENC_B, 1, "APORTES", 7, 99)]), nombre="otro.xlsx")
        self.assertEqual(self.client.delete(f"/api/recaudos/archivos/{d2['id']}").status_code, 200)

    def test_un_excel_por_proyecto_de_ingemax(self):
        d = self.subir(excel_alianza([(ENC_A, 1, "APORTES", 1_000_000, 11), (ENC_DOBLE, 1, "APORTES", 700_000, 12)]))
        self.patch(self.pago(d, ENC_DOBLE)["id"], proyecto_imx=98, id_venta=4)
        d = self.client.get(f"/api/recaudos/archivos/{d['id']}").json()
        self.assertEqual(sorted((g["proyecto_imx"], g["pagos"]) for g in d["proyectos"]), [(98, 1), (99, 1)])
        def encargos(pid):
            r = self.client.get(f"/api/recaudos/archivos/{d['id']}/excel?proyecto={pid}")
            self.assertEqual(r.status_code, 200, r.content)
            return {f[0] for f in list(openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows(values_only=True))[1:]}
        self.assertEqual(encargos(99), {ENC_A})
        self.assertEqual(encargos(98), {ENC_DOBLE})
        d = self.client.get(f"/api/recaudos/archivos/{d['id']}").json()
        self.assertTrue(all(g["generado_en"] for g in d["proyectos"]))
        self.assertEqual(self.client.get(f"/api/recaudos/archivos/{d['id']}/excel?proyecto=12345").status_code, 409)
