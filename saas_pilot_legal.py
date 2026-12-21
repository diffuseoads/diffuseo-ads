"""Public notices for the restricted Stripe test pilot, separate from Shopify.

They are deliberately not commercial terms and must not unlock live payments.
"""
from html import escape

VERSION = '2026-12-21-pilot-1'
PAGES = {
    '/saas/terms': (
        'Conditions du pilote privé', [
            ('Éditeur', 'Salifou COMPAORE, entrepreneur individuel, SIREN 928 987 841, SIRET 928 987 841 00014, adresse professionnelle : 74 boulevard de Graville, 76610 Le Havre, France. Contact : contact@diffuseoads.com.'),
            ('Périmètre', 'Diffuséo Ads est un espace de préparation et d’export de campagnes publicitaires, distinct de Shopify. Cet accès est réservé aux professionnels invités par l’éditeur pour la recette technique. Le pilote ne constitue pas une offre commerciale et ne permet pas de lancer automatiquement une campagne publicitaire.'),
            ('Paiement simulé', 'Stripe est configuré en environnement de test : aucun débit réel ne doit être effectué. Utilisez exclusivement les moyens de paiement de test. L’accès gratuit de trois jours et les simulations d’abonnement ne créent aucun engagement payant.'),
            ('Usage', 'Utilisez des données et contenus fictifs, sans données personnelles de clients, visiteurs ou tiers. N’importez ni listes de contacts ni fichiers confidentiels, ne connectez pas de comptes publicitaires réels sans autorisation et ne transmettez pas de clés privées dans les formulaires.'),
            ('Disponibilité et fin de test', 'Le pilote peut être interrompu ou modifié le temps de corriger les anomalies. Signalez les erreurs au support. Il ne garantit ni la diffusion de campagnes ni un résultat commercial. Vous pouvez demander la clôture du compte de test et la suppression de ses données auprès de l’éditeur, sous réserve de conservation légalement requise.'),
            ('Commercialisation internationale', 'Les futurs abonnements et territoires seront ouverts séparément après vérification des taxes, conditions contractuelles et autorisations locales et des prestataires. Aucun achat en production n’est proposé par ce pilote.'),
        ]),
    '/saas/privacy': (
        'Confidentialité du pilote privé', [
            ('Responsable', 'Salifou COMPAORE, entrepreneur individuel, SIREN 928 987 841, adresse professionnelle : 74 boulevard de Graville, 76610 Le Havre, France. Contact et exercice de vos droits : contact@diffuseoads.com.'),
            ('Données et finalités', 'Nous traitons votre adresse e-mail professionnelle, le nom de l’entreprise, l’identifiant du compte, les preuves d’acceptation, ainsi que les éléments techniques nécessaires à la connexion, la sécurité, la limitation des abus et la réalisation du test. Le compte requiert ces données. Sans elles, nous ne pouvons pas ouvrir l’espace privé. Ne communiquez que vos propres coordonnées et utilisez des contenus et données fictifs dans le pilote.'),
            ('Bases du traitement', 'Les données nécessaires à l’accès et à la recette sont traitées pour fournir le service de test demandé. La sécurisation de l’accès et la prévention des abus relèvent de l’intérêt légitime de l’éditeur. Les éléments nécessaires pour satisfaire les obligations légales sont traités à cette fin. Aucun consentement marketing n’est demandé dans le pilote.'),
            ('Destinataires', 'L’éditeur et les prestataires mobilisés pour la recette : Render pour l’hébergement, Brevo pour l’envoi des liens d’accès et Stripe pour la facturation simulée. Stripe reçoit notamment l’e-mail et le nom de l’entreprise lors du test de paiement ; ne lui fournissez aucune vraie donnée bancaire. Des prestataires peuvent traiter les données en dehors de l’EEE selon leurs conditions et garanties applicables ; les transferts et accords doivent être vérifiés avant une ouverture commerciale. N’utilisez pas les intégrations IA ou publicitaires avec des données personnelles réelles dans le pilote.'),
            ('Conservation', 'Le lien de connexion n’est valable que quinze minutes et une session huit heures. Les liens et sessions expirés sont nettoyés à l’occasion de nouvelles opérations de connexion. Les données de compte et de recette sont conservées le temps nécessaire au test et à son suivi, puis retirées sur demande ou à la clôture de la recette, sous réserve des éléments nécessaires aux obligations légales et à la résolution de litiges. Les journaux techniques et données Stripe suivent aussi les règles des prestataires concernés.'),
            ('Cookie', 'Un cookie de session strictement nécessaire mémorise l’accès sécurisé. Il est limité dans le temps et la déconnexion révoque la session. Aucun suivi marketing autonome n’est intégré à ce parcours de connexion.'),
            ('Vos droits', 'Selon les conditions applicables, vous pouvez demander l’accès, la rectification, l’effacement, la limitation, la portabilité ou vous opposer au traitement fondé sur l’intérêt légitime. Contactez contact@diffuseoads.com. Vous pouvez également saisir la CNIL (www.cnil.fr). Aucune décision commerciale ayant un effet juridique n’est prise par le pilote.'),
        ])
}


def render(path):
    title, sections = PAGES[path]
    body = ''.join(f'<section><h2>{escape(h)}</h2><p>{escape(p)}</p></section>' for h, p in sections)
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(title)} — Diffuséo Ads</title><style>body{{font:16px/1.65 system-ui,sans-serif;color:#173051;background:#f4f7fb;margin:0}}main{{max-width:820px;margin:auto;padding:36px 22px}}h1{{line-height:1.15}}h2{{font-size:20px;margin-top:28px}}a{{color:#245ad1}}.notice{{border-left:4px solid #245ad1;padding-left:14px;color:#51647c}}</style></head>'
            f'<body><main><a href="/saas">Retour à Diffuséo Ads</a><h1>{escape(title)}</h1>'
            f'<p class="notice">Version {VERSION} · Accès réservé aux testeurs · Aucun paiement réel</p>{body}'
            '<p><a href="/saas/terms">Conditions du pilote</a> · <a href="/saas/privacy">Confidentialité</a></p></main></body></html>')
