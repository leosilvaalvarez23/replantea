"""Correos HTML: multipart con texto de respaldo, marca de la empresa y escape de datos."""
from django.core import mail
from django.test import TestCase, override_settings

from correo.mensajes import codigo_firma, codigo_portal, empresa_de_replantea
from empresas.models import Empresa


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   EMAIL_FROM="no-responder@mg.ejemplo.co", EMPRESA_POR_DEFECTO="")
class CorreosHtmlTests(TestCase):
    def setUp(self):
        self.e = Empresa.objects.create(nombre="Constructora Demo", dominio="demo.ejemplo.co",
                                        color_primario="#123456", correo_contacto="ayuda@ejemplo.co")
        self.e.logo.name = "empresas/logos/logo.png"
        self.e.save()

    def test_codigo_portal_lleva_html_texto_y_marca(self):
        codigo_portal("cliente@correo.co", "Ana", "482913", self.e, 10).send()
        m = mail.outbox[0]
        self.assertEqual(m.to, ["cliente@correo.co"])
        self.assertEqual(m.from_email, "Constructora Demo <no-responder@mg.ejemplo.co>")
        self.assertIn("482913", m.subject)
        self.assertIn("482913", m.body)
        html = next(c for c, t in m.alternatives if t == "text/html")
        self.assertIn("482913", html)
        self.assertIn("#123456", html)
        self.assertIn("https://demo.ejemplo.co/media/empresas/logos/logo.png", html)
        self.assertIn("ayuda@ejemplo.co", html)
        self.assertIn("10 minutos", html)

    def test_los_datos_del_cliente_se_escapan(self):
        codigo_portal("c@c.co", "<script>x</script>", "000111", self.e, 10).send()
        html = mail.outbox[0].alternatives[0][0]
        self.assertNotIn("<script>x", html)
        self.assertIn("&lt;script&gt;", html)

    def test_codigo_firma_muestra_proyecto_e_inmueble(self):
        codigo_firma("c@c.co", "Luis", "765432", 10, proyecto="Torres del Parque", inmueble="T1-602",
                     empresa=empresa_de_replantea()).send()
        m = mail.outbox[0]
        html = m.alternatives[0][0]
        for t in ("765432", "Torres del Parque", "T1-602", "firmar electrónicamente", "Constructora Demo"):
            self.assertIn(t, html)
        self.assertIn("Inmueble: T1-602", m.body)

    def test_sin_logo_usa_el_nombre(self):
        self.e.logo = ""
        self.e.save()
        codigo_portal("c@c.co", "", "123123", self.e, 10).send()
        html = mail.outbox[0].alternatives[0][0]
        self.assertNotIn("<img", html)
        self.assertIn("Hola,", html)
