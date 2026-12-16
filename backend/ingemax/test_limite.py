import threading
import time
from unittest import mock

import httpx
from django.test import SimpleTestCase, override_settings

import imx_client
from correo import envio
from ingemax import limite
from ingemax.cliente import ClienteIngemax, IngemaxError


class CupoImxTest(SimpleTestCase):
    def setUp(self):
        limite._semaforo = None

    def tearDown(self):
        limite._semaforo = None

    def _ocupar(self, segundos):
        listo = threading.Event()

        def tener():
            with limite.cupo_imx():
                listo.set()
                time.sleep(segundos)
        h = threading.Thread(target=tener)
        h.start()
        listo.wait()
        return h

    @override_settings(IMX_MAX_SIMULTANEAS=1, IMX_ESPERA_CUPO=0.1, IMX_CACHE_MINUTOS=0)
    def test_portal_sin_cupo_da_error_controlado_sin_llamar(self):
        h = self._ocupar(0.5)
        emp = mock.Mock(pk=1, imx_url_base="https://imx.invalid", imx_token="t")
        with mock.patch("ingemax.cliente.urllib.request.urlopen") as abrir:
            with self.assertRaisesMessage(IngemaxError, "ocupado"):
                ClienteIngemax(emp)._get("obtener-cliente-ext/")
            abrir.assert_not_called()
        h.join()

    @override_settings(IMX_MAX_SIMULTANEAS=1, IMX_ESPERA_CUPO=0.1)
    def test_replantea_sin_cupo_es_error_http(self):
        h = self._ocupar(0.5)
        with mock.patch.dict("os.environ", {"IMX_TOKEN": "t"}):
            with self.assertRaises(httpx.HTTPError):
                imx_client.fetch_proyectos()
        h.join()

    @override_settings(IMX_MAX_SIMULTANEAS=2, IMX_ESPERA_CUPO=5)
    def test_nunca_mas_de_n_a_la_vez(self):
        dentro, maximo, cerrojo = [0], [0], threading.Lock()

        def consulta():
            with limite.cupo_imx():
                with cerrojo:
                    dentro[0] += 1
                    maximo[0] = max(maximo[0], dentro[0])
                time.sleep(0.05)
                with cerrojo:
                    dentro[0] -= 1
        hs = [threading.Thread(target=consulta) for _ in range(8)]
        [h.start() for h in hs]
        [h.join() for h in hs]
        self.assertEqual(maximo[0], 2)


class CorreoSegundoPlanoTest(SimpleTestCase):
    @override_settings(CORREO_ASINCRONO=True)
    def test_no_espera_al_envio(self):
        soltar, hecho = threading.Event(), threading.Event()

        def lento():
            soltar.wait(2)
            hecho.set()
        t = time.perf_counter()
        envio.en_segundo_plano(lento)
        self.assertLess(time.perf_counter() - t, 0.5)
        self.assertFalse(hecho.is_set())
        soltar.set()
        self.assertTrue(hecho.wait(2))

    @override_settings(CORREO_ASINCRONO=True)
    def test_un_error_no_rompe_nada(self):
        listo = threading.Event()

        def falla():
            listo.set()
            raise RuntimeError("smtp caído")
        with self.assertLogs("correo.envio", "ERROR"):
            envio.en_segundo_plano(falla)
            listo.wait(2)
            time.sleep(0.1)
