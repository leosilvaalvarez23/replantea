"""Genera el informe PDF de revisión de la plantilla Excel para VyP."""
from fpdf import FPDF
from datetime import date
import os

FONT_DIR = r"C:\Windows\Fonts"

MESES = ["enero","febrero","marzo","abril","mayo","junio",
         "julio","agosto","septiembre","octubre","noviembre","diciembre"]

def fecha_larga(d):
    return f"{d.day} de {MESES[d.month-1]} de {d.year}"


class PDF(FPDF):
    def setup_fonts(self):
        self.add_font("Cal",  "",  os.path.join(FONT_DIR, "calibri.ttf"))
        self.add_font("Cal",  "B", os.path.join(FONT_DIR, "calibrib.ttf"))
        self.add_font("Cal",  "I", os.path.join(FONT_DIR, "calibrii.ttf"))

    def header(self):
        self.set_font("Cal", "", 9)
        self.set_text_color(120, 120, 120)
        self.cell(0, 7, "Replantea — Revisión de la plantilla Excel — Liquidación de intereses", align="R")
        self.ln(3)
        self.set_draw_color(200, 200, 200)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(4)

    def footer(self):
        self.set_y(-13)
        self.set_font("Cal", "", 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 8, f"Página {self.page_no()}  ·  Confidencial  ·  {fecha_larga(date.today())}", align="C")

    def h1(self, texto):
        self.ln(3)
        self.set_font("Cal", "B", 16)
        self.set_text_color(25, 65, 135)
        self.cell(0, 9, texto, align="C", new_x="LMARGIN", new_y="NEXT")

    def h2(self, texto):
        self.ln(3)
        self.set_font("Cal", "B", 11)
        self.set_text_color(255, 255, 255)
        self.set_fill_color(25, 65, 135)
        self.cell(0, 7, f"  {texto}", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_text_color(30, 30, 30)

    def h3(self, numero, titulo):
        self.ln(3)
        self.set_fill_color(220, 230, 248)
        self.set_font("Cal", "B", 10.5)
        self.set_text_color(25, 65, 135)
        self.cell(0, 7, f"  {numero}  {titulo}", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_text_color(30, 30, 30)

    def p(self, texto, indent=0):
        self.set_font("Cal", "", 10.5)
        self.set_text_color(40, 40, 40)
        self.set_x(10 + indent)
        self.multi_cell(190 - indent, 5.8, texto)
        self.ln(1)

    def bold(self, texto, indent=0):
        self.set_font("Cal", "B", 10.5)
        self.set_text_color(40, 40, 40)
        self.set_x(10 + indent)
        self.multi_cell(190 - indent, 5.8, texto)
        self.ln(1)

    def bullet(self, texto):
        self.set_font("Cal", "", 10.5)
        self.set_text_color(40, 40, 40)
        self.set_x(13)
        self.cell(6, 5.8, "•")
        self.set_x(19)
        self.multi_cell(181, 5.8, texto)
        self.ln(0.5)

    def codigo(self, lineas):
        self.set_fill_color(245, 245, 245)
        self.set_draw_color(200, 200, 200)
        alto = len(lineas) * 5.5 + 4
        x0, y0 = self.get_x(), self.get_y()
        self.rect(13, y0, 184, alto, style="FD")
        self.set_xy(16, y0 + 2)
        self.set_font("Cal", "I", 10)
        self.set_text_color(60, 60, 60)
        for l in lineas:
            self.set_x(16)
            self.cell(0, 5.5, l, new_x="LMARGIN", new_y="NEXT")
        self.ln(2)
        self.set_text_color(40, 40, 40)

    def tabla(self, cabeceras, filas, anchos):
        # cabecera
        self.set_font("Cal", "B", 10)
        self.set_fill_color(25, 65, 135)
        self.set_text_color(255, 255, 255)
        for txt, w in zip(cabeceras, anchos):
            self.cell(w, 7, f"  {txt}", fill=True)
        self.ln()
        # filas
        for i, fila in enumerate(filas):
            par = i % 2 == 0
            self.set_fill_color(237, 242, 252) if par else self.set_fill_color(255, 255, 255)
            destaca = fila[-1]
            self.set_font("Cal", "B" if destaca else "", 10)
            self.set_text_color(25, 65, 135) if destaca else self.set_text_color(40, 40, 40)
            for j, (val, w) in enumerate(zip(fila[:-1], anchos)):
                align = "R" if j > 0 else "L"
                self.cell(w, 6.5, f"  {val}" if j == 0 else val, fill=True, align=align)
            self.ln()
        self.set_text_color(40, 40, 40)
        self.ln(2)

    def recuadro_verde(self, titulo, texto):
        self.ln(2)
        y0 = self.get_y()
        self.set_fill_color(237, 248, 237)
        self.set_draw_color(60, 140, 60)
        self.set_line_width(0.5)
        # alto estimado
        self.rect(10, y0, 190, 28, style="FD")
        self.set_line_width(0.2)
        self.set_xy(14, y0 + 3)
        self.set_font("Cal", "B", 10.5)
        self.set_text_color(30, 100, 30)
        self.cell(0, 6, titulo, new_x="LMARGIN", new_y="NEXT")
        self.set_x(14)
        self.set_font("Cal", "", 10.5)
        self.set_text_color(40, 40, 40)
        self.multi_cell(182, 5.8, texto)


# ─────────────────────────────────────────────────────────────────────────────

pdf = PDF()
pdf.set_margins(10, 15, 10)
pdf.setup_fonts()
pdf.add_page()

# Título
pdf.h1("Revisión de la plantilla Excel")
pdf.set_font("Cal", "", 12)
pdf.set_text_color(80, 80, 80)
pdf.cell(0, 7, "Liquidación de intereses — Viviendas y Proyectos", align="C", new_x="LMARGIN", new_y="NEXT")
pdf.set_font("Cal", "", 9.5)
pdf.cell(0, 6, f"Preparado por Replantea  ·  {fecha_larga(date.today())}", align="C", new_x="LMARGIN", new_y="NEXT")
pdf.ln(3)
pdf.set_draw_color(25, 65, 135)
pdf.set_line_width(0.8)
pdf.line(10, pdf.get_y(), 200, pdf.get_y())
pdf.set_line_width(0.2)
pdf.ln(5)

# Contexto
pdf.h2("Contexto")
pdf.p(
    "Se comparó el motor de cálculo de Replantea con la plantilla Excel que VyP usa "
    "actualmente para liquidar intereses en planes de pago de cuota inicial. La fórmula "
    "de liquidación (interés simple sobre saldo de capital, DAYS360 método US/NASD) es "
    "idéntica en ambos lados y está correctamente implementada. Las diferencias no son "
    "de fórmula sino de estructura de la plantilla."
)
pdf.p(
    "Para la validación se utilizó el negocio A-122 (CAMILO ESTRADA CASTAÑO, Vida Park), "
    "con dos cuotas pendientes de cuota inicial y un crédito hipotecario de $363.031.000."
)

# Problema 1
pdf.h3("Problema 1", "Filas vacías generan interés fantasma")
pdf.p(
    "La plantilla tiene un número fijo de filas (slots). Cuando el último pago real ocurre "
    "antes de que se agoten los slots, las filas restantes —vacías (D = 0, F = 0)— siguen "
    "ejecutando la fórmula de interés sobre el saldo de capital residual, generando cargos "
    "que no corresponden a ningún período real de mora."
)
pdf.tabla(
    ["Concepto", "Monto (COP)"],
    [
        ["H acumulado hasta el pago del crédito (actividad real)",  "$ 841.769", False],
        ["H de 27 filas vacías posteriores al crédito (fantasma)",  "$ 224.330", False],
        ["Total que muestra el Excel",                              "$ 1.066.099", True],
        ["Cálculo correcto (Replantea)",                           "$    791.048", False],
        ["Exceso por filas fantasma",                              "$    275.051", True],
    ],
    [140, 50],
)
pdf.p(
    "El valor que arroja el Excel cambia cada vez que se modifica la fecha de escrituración, "
    "porque eso desplaza cuántos slots quedan vacíos después del crédito. El mismo escenario "
    "puede producir valores completamente distintos dependiendo de cómo esté configurada "
    "la plantilla."
)

# Problema 2
pdf.h3("Problema 2", "El pago del crédito no cierra el saldo de capital")
pdf.p(
    "Cuando la fila del crédito hipotecario tiene demanda igual al pago (D = F), la fórmula "
    "no lleva el saldo de capital a cero. En cambio, el interés acumulado hasta ese punto "
    "se capitaliza (se suma al capital), dejando un saldo residual que las filas vacías del "
    "Problema 1 usan como base para seguir generando interés."
)
pdf.bold("Ejemplo — negocio A-122, fila del crédito ($363.031.000):")
pdf.codigo([
    "Saldo de capital antes del crédito  (J)   =  $817.780",
    "Interés acumulado en ese momento   (IH)   =  $ 23.988",
    "Fórmula cuando D = F:  J_nuevo = J + IH   =  $841.768   (no $0)",
])
pdf.p(
    "El saldo residual de $841.768 sirve de base para las filas vacías del Problema 1, "
    "generando ~$8.418 de interés mensual en cada slot vacío posterior."
)

# Problema 3
pdf.h3("Problema 3", "Filas de propuesta con fechas anteriores a filas del plan")
pdf.p(
    "En algunas configuraciones del template, los slots de propuesta —donde el asesor "
    "ingresa las cuotas propuestas— quedan ubicados en el Excel después de filas del plan "
    "que tienen fechas más tardías. La fórmula de interés usa DAYS360(fecha_anterior, "
    "fecha_actual). Cuando la fecha actual es menor que la anterior, DAYS360 devuelve un "
    "valor negativo, generando un descuento ficticio sin sustento financiero."
)
pdf.bold("Ejemplo observado en la versión original del template:")
pdf.codigo([
    "DAYS360(2028-03-28,  2027-07-30)  =  -238 días",
    "H  =  0,01 × (12 × (−238) / 360) × $830.047  =  −$65.850  (descuento ficticio)",
])

# Cómo lo resuelve Replantea
pdf.h2("Cómo lo resuelve Replantea")
pdf.p(
    "El motor de Replantea construye la línea de tiempo únicamente con fechas donde hay "
    "actividad real (demanda o pago mayor a cero), las ordena cronológicamente y detiene "
    "el cálculo en el último evento registrado."
)
pdf.bullet("Sin slots vacíos: no existen filas residuales que generen interés fantasma.")
pdf.bullet("Sin fechas desordenadas: el orden cronológico garantiza que DAYS360 siempre sea positivo.")
pdf.bullet(
    "Resultado determinístico: el mismo escenario produce siempre el mismo valor, "
    "independientemente de cuántas cuotas tenga el plan o en qué fecha ocurra el crédito."
)
pdf.bullet(
    "Auditable: cada fila del cálculo corresponde a un evento real (cuota del plan "
    "o pago del comprador)."
)

# Recomendación
pdf.recuadro_verde(
    "Recomendación",
    "La fórmula del Excel es válida como referencia conceptual. La plantilla como "
    "herramienta operativa tiene fragilidades que producen resultados incorrectos e "
    "inconsistentes según cómo se llene. Replantea reemplaza esa plantilla con un "
    "cálculo robusto, trazable y auditable."
)

out = "Revision_Plantilla_Excel_VyP.pdf"
pdf.output(out)
print(f"PDF generado: {out}")
