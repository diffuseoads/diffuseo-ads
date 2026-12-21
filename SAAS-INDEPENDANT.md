# Diffuséo Ads – espace professionnel indépendant

Ce changement ajoute /saas et /saas/dashboard à l’origine existante, derrière un interrupteur
désactivé par défaut. Ne pas modifier le domaine de production Shopify ni ses callbacks.
Configurer SAAS_BASE_URL=https://app.diffuseoads.com sans modifier APP_URL (Shopify).
L'adresse commerciale diffuseoads.com doit conserver son portail et pointer vers
https://app.diffuseoads.com/saas lorsqu'il sera prêt.

## Sécurité et limites

- Identités indépendantes aléatoires (saas_...), lien e-mail à usage unique et expiration, cookie Secure HttpOnly, contrôle d'origine des écritures, base SQLite distincte sur le volume existant.
- L'accès gratuit de 3 jours reste sans inscription Stripe ni reconduction ; les fonctionnalités serveur restent protégées par le contrôle de forfait.
- Le mode Stripe test exclut l'inscription publique. Utiliser SAAS_TEST_EMAILS pour une liste restreinte.
- Les plans Shopify restent inchangés. Pour le SaaS, les fonctions marketing disponibles sont la préparation/export, les connexions autorisées, et l'assistant IA selon quota. Le pixel e-commerce indépendant et les statistiques visiteurs sans intégration ne sont pas inclus ; ne pas les présenter comme opérationnels.
- Les régies nécessitent toujours leurs autorisations. L'activation publicitaire directe SaaS est bloquée.
- La signature du webhook, le mode Stripe et les six prix doivent être configurés ; aucune activation sur simple retour de Checkout. Le webhook suit les abonnements, paiements et risques ; les remboursements et alertes nécessitent revue manuelle. Le portail Stripe doit être configuré avec les seuls produits Ads. Conserver les données de facturation selon les obligations applicables.

## Déploiement progressif

1. Vérifier CI et regression Shopify. Déployer d'abord avec SAAS_ENABLED=0. Conserver la sauvegarde du disque /data.
2. Préparer une sandbox Stripe et des produits distincts Starter (19 USD/mois), Pro (49), Business (99), prix annuels comme dans billing. Configurer les six prix dédiés, test mode, clé à permissions minimales, portail client dédié SAAS_STRIPE_PORTAL_CONFIGURATION et webhook /webhooks/stripe-ads. Événements : checkout.session.completed, checkout.session.async_payment_succeeded, checkout.session.async_payment_failed, customer.subscription.created/updated/deleted, invoice.paid, invoice.payment_failed, charge.dispute.created, charge.refunded, radar.early_fraud_warning.created.
3. Configurer expéditeur vérifié Brevo, clé spécifique, URL/version de CGV B2B Ads et confidentialité valides. Garder SAAS_PUBLIC_SIGNUP=0 ; activer SAAS_ENABLED et limiter SAAS_TEST_EMAILS.
4. Tester avec deux comptes : inscription/lien/rejeu/déconnexion, isolation des connexions, trois jours gratuits, checkout sandbox, webhook signé/idempotent, portail, annulation et remboursement, fermeture de l'accès, exports, et Shopify toujours opérationnel. Vérifier les logs sans journaliser de secrets.
5. Tests affichage sur mobile et desktop + validation juridique et commerciale, vérification de la taxation et des factures. Configurer Stripe live et ses nouveaux secrets/prix et webhook. Ouvrir les inscriptions seulement après ce contrôle.
6. Ajouter le lien /saas au portail public diffuseoads.com sans changer les liens des autres apps ni les DNS existants.

Ne jamais renseigner de vraies clés dans le dépôt. Utiliser le coffre de secrets Render.
