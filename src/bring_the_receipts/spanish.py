"""The texts of the documents in Spanish, for the page of the game.

The sealed documents are in English. These texts only draw another picture of the same data, so the
numbers, the names and the accounts are the same. The dates are always short, because the long ones
do not fit in some layouts.
"""

from __future__ import annotations

import re
from datetime import date

MONTHS = "ene feb mar abr may jun jul ago sep oct nov dic".split()
RATE = re.compile(r"(.+) \((.+)%\)")
# How the bank starts the description of each movement
MOVEMENTS = (
    ("TRF INV ", "TRANSF FACT "),
    ("TRF IN ", "ABONO "),
    ("TRF ", "TRANSF "),
    ("CARD SALES ", "VENTAS TARJETA "),
    ("PAYROLL ", "SUELDOS "),
    ("BANK FEE MONTHLY", "COMISION MENSUAL"),
    ("BANK FEE TRANSFERS", "COMISION TRANSF"),
    ("ONLINE PMT ", "PAGO EN LINEA "),
)
TEXTS = {
    "INVOICE": "FACTURA",
    "Invoice": "Factura",
    "BILL": "FACTURA",
    "Bill": "Factura",
    "CREDIT NOTE": "NOTA DE CRÉDITO",
    "Credit note": "Nota de crédito",
    "Invoice no.": "Factura n.º",
    "Invoice No.": "Factura n.º",
    "Bill no.": "Factura n.º",
    "Invoice number": "Número de factura",
    "Invoice #": "Factura #",
    "Credit note no.": "Nota de crédito n.º",
    "PO": "Orden",
    "Your order": "Su orden",
    "Order ref.": "Ref. de orden",
    "Purchase order": "Orden de compra",
    "Customer PO": "Orden del cliente",
    "PO number": "Orden n.º",
    "Invoice date": "Fecha",
    "Issued": "Emitida",
    "Bill date": "Fecha",
    "Date of issue": "Fecha de emisión",
    "Issued on": "Emitida el",
    "Credit date": "Fecha del crédito",
    "Due date": "Vence",
    "Pay by": "Pagar hasta",
    "Payment due": "Vence",
    "Due on": "Vence el",
    "Due by": "Vence el",
    "Bill to": "Facturar a",
    "Invoice to": "Cliente",
    "Billed to": "Facturado a",
    "Charged to": "Cargo a",
    "Customer": "Cliente",
    "For": "Para",
    "Tax ID": "Id. fiscal",
    "Tax reg.": "Reg. fiscal",
    "Tax number": "Número fiscal",
    "Tax registration": "Registro fiscal",
    "Supplier tax no.": "N.º fiscal del proveedor",
    "Bank account": "Cuenta bancaria",
    "Pay into account": "Pagar en la cuenta",
    "Account to pay": "Cuenta a pagar",
    "Payable to account": "Pagar en la cuenta",
    "Remit to account": "Pagar en la cuenta",
    "Send payment to": "Enviar el pago a",
    "Subtotal": "Subtotal",
    "Net amount": "Importe neto",
    "Sum of items": "Suma",
    "Net": "Neto",
    "Items": "Artículos",
    "Tax": "Impuesto",
    "Sales tax": "Impuesto",
    "Total (USD)": "Total (USD)",
    "Total due (USD)": "Total a pagar (USD)",
    "Amount to pay (USD)": "Total a pagar (USD)",
    "Total, US dollars": "Total, en dólares",
    "Total USD": "Total USD",
    "Total in USD": "Total en USD",
    "Total credit (USD)": "Crédito total (USD)",
    "Description": "Descripción",
    "Qty": "Cant.",
    "Unit price": "Precio",
    "Amount": "Importe",
    "Item": "Artículo",
    "Quantity": "Cantidad",
    "Price each": "Precio c/u",
    "Line total": "Importe",
    "What": "Qué",
    "Units": "Cantidad",
    "Each": "Precio",
    "Particulars": "Concepto",
    "Price": "Precio",
    "Rate": "Precio",
    "Reason": "Motivo",
    "Thank you for your business.": "Gracias por su compra.",
    "Questions about this invoice? We are happy to help.": (
        "¿Dudas sobre esta factura? Con gusto le ayudamos."
    ),
    "It was a pleasure to work with you.": "Fue un gusto trabajar con ustedes.",
    "With our compliments.": "Con nuestros saludos.",
    "Keep this copy for your records.": "Guarde esta copia para sus registros.",
    "Made with care.": "Hecho con cuidado.",
    "We will return this amount to your bank account.": (
        "Devolveremos este importe a su cuenta bancaria."
    ),
    "Fictional document": "Documento ficticio",
    "RECEIVED": "RECIBIDO",
    "Business account": "Cuenta de empresa",
    "Account statement": "Estado de cuenta",
    "All amounts are in US dollars (USD)": "Todo está en dólares (USD)",
    "US dollars (USD)": "Dólares (USD)",
    "Account holder": "Titular",
    "Account number": "Número de cuenta",
    "Period": "Período",
    "Opening balance": "Saldo inicial",
    "Closing balance": "Saldo final",
    "Balance brought forward": "Saldo anterior",
    "Balance carried forward": "Saldo que pasa",
    "Operation": "Operación",
    "Date": "Fecha",
    "Account": "Cuenta",
    "Balance": "Saldo",
    "Carpet deep clean, per room": "Limpieza de alfombra, por sala",
    "Window cleaning": "Limpieza de ventanas",
    "Cleaning supplies, restock": "Productos de limpieza",
    "Office cleaning, per visit": "Limpieza de oficina, por visita",
    "Safety gloves, pack of 24": "Guantes de seguridad, 24",
    "Shelf brackets, box of 50": "Soportes de repisa, caja de 50",
    "Cordless drill": "Taladro inalámbrico",
    "Work lamp": "Lámpara de trabajo",
    "Air filter replacement": "Cambio de filtro de aire",
    "Electrical check": "Revisión eléctrica",
    "Plumbing repair, per hour": "Reparación de tuberías, por hora",
    "Boiler inspection": "Inspección de caldera",
    "Office chair": "Silla de oficina",
    "Desk lamp": "Lámpara de escritorio",
    "Setup of new user": "Alta de usuario nuevo",
    "Team licence, per seat": "Licencia, por usuario",
    "Remote support, per hour": "Soporte remoto, por hora",
    "Cloud backup, monthly": "Copia en la nube, mensual",
    "Part of the order was cancelled": "Se canceló una parte del pedido",
    "A4 paper, box of 5 reams": "Papel A4, caja de 5 resmas",
    "Kraft envelopes, pack of 500": "Sobres kraft, paquete de 500",
    "Archive boxes, pack of 20": "Cajas de archivo, 20",
    "Notebooks, pack of 12": "Cuadernos, paquete de 12",
    "Lunch buffet, per person": "Almuerzo bufé, por persona",
    "Coffee service, per day": "Servicio de café, por día",
    "Fruit basket, large": "Canasta de frutas, grande",
    "Sandwich platter": "Bandeja de sándwiches",
    "Same-day delivery": "Entrega el mismo día",
    "Pallet transport": "Transporte de palés",
    "Next-day parcel": "Paquete para el día siguiente",
    "Storage, per week": "Almacenaje, por semana",
    "Flyers, 1,000 copies": "Volantes, 1,000 copias",
    "Business cards, box of 250": "Tarjetas, caja de 250",
    "Roll-up banner": "Banner enrollable",
    "Bound catalogue": "Catálogo encuadernado",
    "Folding table": "Mesa plegable",
    "Filing cabinet": "Archivador",
    "Page {} of {}": "Página {} de {}",
    "{} to {}": "{} al {}",
}


def say(text: str) -> str:
    """A label or an item in Spanish. If it is not in the table, somebody forgot it."""
    if rate := RATE.fullmatch(text):
        return f"{TEXTS[rate[1]]} ({rate[2]} %)"
    return TEXTS[text]


def movement(description: str) -> str:
    for english, spanish in MOVEMENTS:
        if description.startswith(english):
            return spanish + description.removeprefix(english)
    return description


def short_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"
