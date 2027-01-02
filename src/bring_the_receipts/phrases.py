"""Every sentence that the judge says, in English and in Spanish, for people who do not know
accounting. ``judge.py`` decides which one is true, and here there is only how to say it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

LANGUAGES = ("en", "es")


def money(amount: Decimal) -> str:
    """An amount as the invoices print it: 1,725.98."""
    return f"{amount:,.2f}"


PHRASES: dict[str, dict[str, str]] = {
    # Errors
    "duplicate_payment": {
        "en": "Invoice {invoice} is for {total}, but the bank paid it more than once: {payments}.",
        "es": "La factura {invoice} es de {total}, pero el banco la pagó más de una vez: "
        "{payments}.",
    },
    "duplicate_invoice": {
        "en": "Invoices {invoices} charge the same purchase order, {orders}. Each order is charged "
        "only once.",
        "es": "Las facturas {invoices} cobran la misma orden de compra, {orders}. Cada orden se "
        "cobra una sola vez.",
    },
    "paid_too_much": {
        "en": "Invoice {invoice} says {total}, but the bank paid {paid} ({payments}). That is "
        "{difference} too much.",
        "es": "La factura {invoice} dice {total}, pero el banco pagó {paid} ({payments}). Son "
        "{difference} de más.",
    },
    "paid_too_little": {
        "en": "Invoice {invoice} says {total}, but the bank paid {paid} ({payments}). That is "
        "{difference} too little.",
        "es": "La factura {invoice} dice {total}, pero el banco pagó {paid} ({payments}). Son "
        "{difference} de menos.",
    },
    "swapped_digits": {
        "en": "Invoice {invoice} says {total}, but the bank paid {paid} ({payments}). Two digits "
        "changed places.",
        "es": "La factura {invoice} dice {total}, pero el banco pagó {paid} ({payments}). Dos "
        "números cambiaron de lugar.",
    },
    "payment_without_invoice": {
        "en": "The bank paid {amount} ({payment}), but no invoice asks for that money.",
        "es": "El banco pagó {amount} ({payment}), pero ninguna factura pide ese dinero.",
    },
    "unpaid_invoice": {
        "en": "Invoice {invoice}, for {total}, had to be paid by {due}. The bank statement goes up "
        "to {end}, and that payment is not there.",
        "es": "La factura {invoice}, de {total}, se debía pagar a más tardar el {due}. El extracto "
        "del banco llega hasta el {end}, y ese pago no está.",
    },
    "different_bank_account": {
        "en": "The approved account of {supplier} is {account}, but another one is in {documents}: "
        "{other}.",
        "es": "La cuenta aprobada de {supplier} es {account}, pero en {documents} aparece otra: "
        "{other}.",
    },
    "lookalike_supplier": {
        "en": 'Invoice {invoice} comes from "{name}", but the approved supplier is "{approved}" '
        "({supplier}). The names are not the same.",
        "es": 'La factura {invoice} es de "{name}", pero el proveedor aprobado es "{approved}" '
        "({supplier}). Los nombres no son iguales.",
    },
    "wrong_tax": {
        "en": "{rate}% of {subtotal} is {right}, but invoice {invoice} charges {tax} of tax.",
        "es": "El {rate} % de {subtotal} es {right}, pero la factura {invoice} cobra {tax} de "
        "impuesto.",
    },
    # Traps
    "twin_purchases": {
        "en": "It is not an error: invoices {invoices} are equal, but they have different purchase "
        "orders, {orders}. They are two purchases.",
        "es": "No es un error: las facturas {invoices} son iguales, pero tienen órdenes de compra "
        "distintas, {orders}. Son dos compras.",
    },
    "split_payment": {
        "en": "It is not an error: invoice {invoice} was paid in {count} parts that together add "
        "up to the total, {total}: {payments}.",
        "es": "No es un error: la factura {invoice} se pagó en {count} partes que juntas suman el "
        "total, {total}: {payments}.",
    },
    "refund": {
        "en": "It is not an error: the supplier gave back {amount} of invoice {invoice} "
        "({refund}). Credit note {note} explains it.",
        "es": "No es un error: el proveedor devolvió {amount} de la factura {invoice} ({refund}). "
        "La nota de crédito {note} lo explica.",
    },
    "next_month_payment": {
        "en": "It is not an error: invoice {invoice} was paid in the next month, on {paid} "
        "({payment}), but in time. It could be paid until {due}.",
        "es": "No es un error: la factura {invoice} se pagó al mes siguiente, el {paid} "
        "({payment}), pero a tiempo. Se podía pagar hasta el {due}.",
    },
    "not_due_yet": {
        "en": "It is not an error: {owed} of invoice {invoice} is still to be paid, but there is "
        "time until {due}, and the bank statement ends before, on {end}.",
        "es": "No es un error: faltan por pagar {owed} de la factura {invoice}, pero hay tiempo "
        "hasta el {due}, y el extracto del banco termina antes, el {end}.",
    },
    # Why a document is right
    "tax_is_right": {
        "en": "The tax is right: {rate}% of {subtotal} is {tax}, as invoice {invoice} says.",
        "es": "El impuesto está bien: el {rate} % de {subtotal} es {tax}, como dice la factura "
        "{invoice}.",
    },
    "amount_is_right": {
        "en": "Invoice {invoice} says {total}, and the bank paid the same ({payments}).",
        "es": "La factura {invoice} dice {total}, y el banco pagó lo mismo ({payments}).",
    },
    "has_invoice": {
        "en": "Payment {payments} does have an invoice: {invoice}, for {total}.",
        "es": "El pago {payments} sí tiene factura: {invoice}, de {total}.",
    },
    "already_paid": {
        "en": "Invoice {invoice} is paid: {payments}.",
        "es": "La factura {invoice} sí está pagada: {payments}.",
    },
    "right_account": {
        "en": "The account in {documents} is the approved one of {supplier}: {account}.",
        "es": "La cuenta que aparece en {documents} es la aprobada de {supplier}: {account}.",
    },
    "approved_name": {
        "en": '"{name}" is in the list of approved suppliers ({supplier}), written exactly the '
        "same.",
        "es": '"{name}" está en la lista de proveedores aprobados ({supplier}), escrito '
        "exactamente igual.",
    },
    "no_invoice_needed": {
        "en": '{movement} says "{text}". Sales, wages and bank fees do not need an invoice.',
        "es": '{movement} dice "{text}". Las ventas, los sueldos y las comisiones del banco no '
        "necesitan factura.",
    },
    "money_in": {
        "en": "{movement} is money that came in. Only payments need an invoice.",
        "es": "{movement} es dinero que entró. Solo los pagos necesitan factura.",
    },
    "credit_note": {
        "en": "Credit note {note} takes {amount} off invoice {invoice}.",
        "es": "La nota de crédito {note} descuenta {amount} de la factura {invoice}.",
    },
    # What the judge says without looking if there is an error
    "needs_payment": {
        "en": "The proof is missing. To accuse that, you also need a bank payment.",
        "es": "Falta la prueba. Para acusar de eso hace falta también un pago del banco.",
    },
    "needs_invoice": {
        "en": "The proof is missing. To accuse that, you also need the invoice.",
        "es": "Falta la prueba. Para acusar de eso hace falta también la factura.",
    },
    "needs_two_payments": {
        "en": "The proof is missing. To accuse that, you need both payments.",
        "es": "Falta la prueba. Para acusar de eso hacen falta los dos pagos.",
    },
    "needs_two_invoices": {
        "en": "The proof is missing. To accuse that, you need both invoices.",
        "es": "Falta la prueba. Para acusar de eso hacen falta las dos facturas.",
    },
    "not_together": {
        "en": "These documents do not go together.",
        "es": "Estos documentos no van juntos.",
    },
    "not_in_case": {
        "en": "Not in this case: {documents}.",
        "es": "No está en este caso: {documents}.",
    },
    "not_enough": {
        "en": "The documents do not prove it.",
        "es": "Los documentos no lo prueban.",
    },
    "another_type": {
        "en": "There is a problem, but it is of another type.",
        "es": "Hay un problema, pero es de otro tipo.",
    },
}

# The names of the errors and of the traps
NAMES: dict[str, dict[str, str]] = {
    "duplicate_payment": {"en": "Invoice paid twice", "es": "Factura pagada dos veces"},
    "duplicate_invoice": {"en": "Order invoiced twice", "es": "Orden cobrada dos veces"},
    "wrong_amount": {"en": "Wrong amount", "es": "Monto equivocado"},
    "swapped_digits": {"en": "Swapped digits", "es": "Números cambiados de lugar"},
    "payment_without_invoice": {"en": "Payment without invoice", "es": "Pago sin factura"},
    "unpaid_invoice": {"en": "Unpaid invoice", "es": "Factura sin pagar"},
    "different_bank_account": {"en": "Another bank account", "es": "Otra cuenta de banco"},
    "lookalike_supplier": {"en": "Almost the same supplier", "es": "Proveedor casi igual"},
    "wrong_tax": {"en": "Wrong tax", "es": "Impuesto equivocado"},
    "twin_purchases": {"en": "Two equal purchases", "es": "Dos compras iguales"},
    "split_payment": {"en": "Paid in parts", "es": "Pago en partes"},
    "refund": {"en": "Refund", "es": "Devolución"},
    "next_month_payment": {"en": "Paid in the next month", "es": "Pago al mes siguiente"},
    "not_due_yet": {"en": "Not due yet", "es": "Todavía hay tiempo para pagar"},
}

# What the commands write around the sentences
LABELS: dict[str, dict[str, str]] = {
    "case": {"en": "Case {case}", "es": "Caso {case}"},
    "proven": {"en": "PROVEN", "es": "PROBADA"},
    "wrong_type": {"en": "WRONG TYPE", "es": "TIPO EQUIVOCADO"},
    "not_proven": {"en": "NOT PROVEN", "es": "NO PROBADA"},
    "proof": {"en": "Proof: {documents}", "es": "Prueba: {documents}"},
    "money_at_stake": {"en": "Money at stake: {money}", "es": "Dinero en juego: {money}"},
    "no_accusations": {"en": "There are no accusations.", "es": "No hay acusaciones."},
    "no_score_yet": {
        "en": "The score comes when the case is revealed.",
        "es": "El puntaje sale cuando se revela el caso.",
    },
    "score": {"en": "Score", "es": "Puntaje"},
    "found": {
        "en": "Errors found: {count} of {total}",
        "es": "Errores encontrados: {count} de {total}",
    },
    "missed": {"en": "Errors not found: {count}", "es": "Errores sin encontrar: {count}"},
    "false": {"en": "False accusations: {count}", "es": "Acusaciones falsas: {count}"},
    "wrong_types": {"en": "Wrong type: {count}", "es": "Tipo equivocado: {count}"},
    "points": {
        "en": "Points: {points} (errors found, minus false accusations, minus wrong types)",
        "es": "Puntos: {points} (errores encontrados, menos acusaciones falsas, menos tipos "
        "equivocados)",
    },
    "money_found": {
        "en": "Money found: {money} of {total}",
        "es": "Dinero encontrado: {money} de {total}",
    },
    "errors": {"en": "Errors: {count}", "es": "Errores: {count}"},
    "traps": {"en": "Traps: {count}", "es": "Trampas: {count}"},
}

AND = {"en": "and", "es": "y"}
DATE = {"en": "{day} {month} {year}", "es": "{day} de {month} de {year}"}
MONTHS = {
    "en": "January February March April May June July August September October November December",
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre "
    "diciembre",
}


def _write(value: object, language: str) -> str:
    """A value as a person reads it."""
    if isinstance(value, Decimal):
        return money(value)
    if isinstance(value, date):
        month = MONTHS[language].split()[value.month - 1]
        return DATE[language].format(day=value.day, month=month, year=value.year)
    if isinstance(value, tuple):
        *first, last = (_write(one, language) for one in value)
        return f"{', '.join(first)} {AND[language]} {last}" if first else last
    return str(value)


def say(language: str, text: dict[str, str], /, **values: object) -> str:
    """One of the texts of this file in a language, with its values."""
    return text[language].format(**{name: _write(v, language) for name, v in values.items()})
