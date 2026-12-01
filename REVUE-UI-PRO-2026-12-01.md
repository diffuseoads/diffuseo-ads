# Revue globale de Diffuséo Ads — 1er décembre 2026

## Périmètre réalisé

Inspection des principaux points de contact : index.html (structure, CSS, JS), app_config.py, server.py, shopify_catalog.py, standalone_auth.py, connecteurs, facturation, Dockerfile, Render, README et tests.

### Correctifs intégrés dans cette branche

1. **Interface plus professionnelle** : hiérarchie visuelle, en-tête, hero, espacement des sections, cartes, champs, boutons, état focus, forfaits et tendances d'audience.
2. **Responsive** : seuils mobiles à 790 et 480 px ; pas de débordement horizontal prévu dans la grille ; espacement régulier.
3. **Accessibilité** : cibles tactiles améliorées pour les liens publicitaires, contraste du texte blanc sur leurs couleurs, focus clavier visible et respect du mouvement réduit.
4. **Cohérence des régies** : correction d'une ancienne règle CSS (#connections .adLinks a) qui pouvait écraser les couleurs ; les huit liens officiels sont conservés sans recréer « Connecter ».
5. **Messages réalistes** : retrait de la promesse de connexion universelle « en un clic » et du message invitant à cliquer sur des boutons supprimés. Traductions ajoutées pour les principaux nouveaux textes.
6. **Sécurité** : neutralisation du drapeau hérité `ALLOW_STANDALONE=1` en environnement HTTPS. Le mode de démonstration sans identification reste uniquement sur localhost ; en production, les sessions Shopify et l'authentification indépendante restent obligatoires.
7. **Non-régression** : nouveaux tests des liens, couleurs, accessibilité, responsive, traductions, messages et séparation production/local.

### Points conservés sans modification

- Shopify Admin/App Bridge, permissions Shopify, abonnements et facturation.
- OAuth Meta, Google, TikTok, Microsoft, Pinterest ; cookies administrateur protégés.
- Liens des huit régies, « Tout connecter », « Actualiser », Telegram Ads.
- Analytics, IA, génération d'annonces, vidéo, voix off, langues existantes.
- Endpoints API, schémas de base de données, déploiement Docker et disque persistant.

## Ce qui n'est **pas** certifié par cette revue

- Connexion effective aux comptes publicitaires avec les clés et permissions réelles des fournisseurs.
- Acceptation ou conformité finale de l'application par Shopify App Store et chaque régie.
- Tests visuels automatisés sur de vrais navigateurs, appareils mobiles et comptes clients : aucune capture navigateur pilotée n'a été exécutée.
- Paiements réels, installations de boutiques réelles, performances sous forte charge, audit de pénétration indépendant et conformité juridique exhaustive.

L'absence de bouton individuel « Connecter » reste volontaire et fait suite à la demande du propriétaire : seuls les **liens officiels** et les mécanismes OAuth existants sont conservés.

Avant toute affirmation « audité de A à Z », il faut compléter des tests d'intégration OAuth réels, un test Shopify Admin embarqué, des tests de paiement en bac à sable, des vérifications navigateur et une revue de sécurité professionnelle.
