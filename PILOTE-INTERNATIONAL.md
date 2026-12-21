# Diffuséo Ads : recette privée et lancement B2B international

Décision utilisateur du 21 décembre 2026 : périmètre commercial international.
Les forfaits existants restent en USD : Starter 19/189, Pro 49/488,
Business 99/986 (mensuel/annuel). Shopify demeure séparé.

## Recette privée, uniquement en mode Stripe test

- SAAS_ENABLED=1 ; SAAS_PUBLIC_SIGNUP=0 ; SAAS_STRIPE_MODE=test ;
  SAAS_COMMERCIAL_APPROVED=0.
- SAAS_TERMS_URL=https://app.diffuseoads.com/saas/terms,
  SAAS_PRIVACY_URL=https://app.diffuseoads.com/saas/privacy,
  SAAS_TERMS_VERSION=2026-12-21-pilot-1.
- SAAS_TEST_EMAILS : coordonnées des seuls testeurs autorisés ; utiliser des
  données fictives et des moyens de paiement de test.
- Clés Stripe test et Brevo dans Render seulement ; adresse d'envoi Brevo
  vérifiée. Valider réception, accès, isolation des comptes, création de
  checkout, webhook, annulation et remboursement simulé.

## Commercialisation internationale — validations nécessaires, pas une déclaration de conformité

1. Définir les pays B2B effectivement servis et vérifier les restrictions,
   la disponibilité des régies, les sanctions et conditions Stripe. Ne pas
   assimiler lancement international à une ouverture sans limite territoriale.
2. Vérifier les règles de TVA et taxes locales par territoire, y compris les
   formalités UE pour les prestations B2B, les justificatifs du statut
   professionnel et du lieu d'établissement, les mentions de facture et les
   éventuelles immatriculations fiscales. Le régime français de franchise
   ne suffit pas à déterminer le traitement des ventes étrangères.
3. Établir des CGV commerciales et conditions de service propres à Ads :
   prix et devise, taxes affichées avant paiement, trois jours gratuits
   sans renouvellement par défaut, choix explicite de souscription, reconduction,
   annulation, impayés, droits sur les contenus, limites des régies et absence
   de garantie de résultat, traitement des litiges et droits impératifs.
4. Mettre en place les contrôles de pays / statut B2B et de fiscalité avant
   l'encaissement. Configurer Stripe Tax selon les immatriculations nécessaires ;
   contrôler les adresses de facturation, preuves, factures et avoirs en sandbox.
   La configuration Stripe test actuelle ne constitue pas un calcul fiscal validé.
5. Contrats de traitement des données (art. 28 RGPD selon les rôles),
   transferts internationaux, sous-traitants, politique de conservation et
   suppression effective, réponse aux droits et consentements. Les pages du
   pilote ne couvrent que la recette privée : préparer la version commerciale
   et les traductions requises pour les pays retenus.
6. Recette des parcours autorisés de chaque régie et des connexions SaaS ;
   collecte autonome de données marketing et activation de dépenses restent
   désactivées tant qu'elles ne sont pas testées et autorisées.
7. Utiliser de nouvelles clés, prix et webhook Stripe LIVE distincts et une
   version commerciale validée des CGV/confidentialité. Ne positionner
   SAAS_COMMERCIAL_APPROVED=1 et SAAS_PUBLIC_SIGNUP=1 qu'après les contrôles
   documentés et une validation explicite de l'ouverture réelle.
8. Ajouter le lien d'accès SaaS au portail diffuseoads.com après validation,
   en conservant les liens, domaines et forfaits des autres applications.

Sources à consulter avec le conseil fiscal/juridique :
- DGFiP : https://www.impots.gouv.fr/professionnel/prestations-entre-assujettis
- Service public (franchise TVA) : https://entreprendre.service-public.gouv.fr/vosdroits/F21746
- Service public (facturation) : https://entreprendre.service-public.gouv.fr/vosdroits/F23208
- CNIL (transparence) : https://www.cnil.fr/fr/conformite-rgpd-information-des-personnes-et-transparence
- CNIL (RGPD, art. 28) : https://www.cnil.fr/fr/reglement-europeen-protection-donnees/chapitre4
