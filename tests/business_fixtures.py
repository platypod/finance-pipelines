"""Invented documents in the four layouts the business parser reads (no real name, client or figure)."""


def invoice(number="2099001", date="31/01/2099", start="01/01/2099", end="31/01/2099", days="10", amount="5 000,00",
            total=None, v2=False) -> str:
    ref = "N° de commande de Acme : N° PO-1\nRéférence Acheteur : RA-1" if v2 else "Bon de commande : N° PO-1"
    return f"""Alex Example
Facture n°{number}
Date {date}
{ref}
Facturer à
Acme
Service Comptabilité
Prestation Consulting
Période {start} - {end}
Nombre de jours {days}
Montant hors taxe {amount} €
Taux TVA 0 % (TVA non applicable, article 293B du CGI)
TOTAL {total or amount} €
"""


def recap(period="mars 2099", turnover="5 000", contributions="1 280", cfp="10", vl="110", total="1 400", paid=None,
          old=False) -> str:
    if old:  # earliest template: no per-line totals and CFP, two rates only
        line = f"Recettes des activités libérales {turnover} € - {contributions} € - {vl} €\n(BNC) (25,6%) (2,2%)"
    else:
        line = (f"Recettes des activités libérales {turnover} € {total} € {contributions} € {cfp} € {vl} €\n"
                "(BNC) (28%) (25,60%) (0,20%) (2,20%)")
    return f"""Récapitulatif de votre déclaration en ligne
Régime micro-social simplifié - {period}
Résumé de la déclaration et du paiement effectué
Site internet {turnover} € {total} € {paid or total} € 28/04/2099 Carte Bancaire
Déclaration de chiffre d’affaires
Montant totaux {turnover} € {total} € {contributions} € {cfp} € {vl} €
{line}
Chiffre d’affaires des activités de 0 € 0 € 0 € 0 € 0 €
ventes de marchandises et
assimilées (BIC ventes)
"""


def receipt(period="Avril 2099", turnover="5 000", contributions="1 280", cfp="10", vl="110", total="1 400") -> str:
    return f"""DÉCLARATION MENSUELLE DE CHIFFRE D'AFFAIRES
Régime micro-social simplifié
{period}
Cet accusé de réception précise la date et l'heure à laquelle vous avez effectué votre déclaration.
Millésime de la déclaration {period}
Date et heure d'échéance le 31/05/2099 à 23:59
Date et heure de la déclaration le 02/05/2099 à 10:00
Chiffre d'affaires des ventes de marchandises 0 €
Chiffre d'affaires des prestations de services commerciales ou artisanales 0 €
Chiffre d'affaires des autres prestations de services {turnover} €
538 - Prestations de services (BIC) 21,20% 0 €
528 - Vente de marchandises (BIC) 12,30% 0 €
791 - Prestations de services (BNC) 25,60% {contributions} €
573 - Versement liberatoire de l'impot sur le revenu (Prestations BNC) 2,20% {vl} €
578 - FORMATION PROF. OBLIGATOIRE 0,20% {cfp} €
{total} €
Déduction éventuelle 0 €
Montant à payer {total} €
Paiement par carte bancaire enregistré le 02/05/2099 {total} €
"""
