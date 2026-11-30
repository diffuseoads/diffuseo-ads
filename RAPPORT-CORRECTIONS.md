# Rapport de corrections — Diffuséo Ads

Date de contrôle : 30 novembre 2026

## Corrections appliquées

1. **Exposition de fichiers internes** : le serveur HTTP ne sert plus le dépôt comme un répertoire statique. Seule l'interface d'accueil et l'icône publique explicitement autorisée sont servies en statique. Les sources Python, `.env`, `connections.json`, les documents internes et le dossier de données renvoient désormais une erreur 404.
2. **Tests de sécurité** : ajout de tests HTTP vérifiant l'accès à l'interface et le refus d'accès aux fichiers sensibles.
3. **Dépendance GeoIP** : `maxminddb` est traité comme facultatif dans le contrôle des outils, conformément au code qui sait fonctionner avec les en-têtes du proxy sans base locale. `cryptography` reste une dépendance obligatoire.
4. **Documentation** : correction du README et du dossier de revue pour ne plus présenter comme acquises une mise en production, une connexion publicitaire ou des statistiques qui nécessitent encore une validation externe.
5. **Image Docker** : exclusion explicite des fichiers d'environnement, du dépôt Git, des tests et des caches.

## Vérifications exécutées

- `python -m py_compile *.py` : réussi.
- `python -m pytest -q` : **67 tests réussis** (dont 9 sous-cas de sécurité).
- `node --check` sur les deux scripts JavaScript des extensions : réussi.
- Lecture de tous les fichiers JSON : réussie.
- Test HTTP local : `/` et l'icône répondent 200 ; sources Python, `.env`, `connections.json`, documents internes et données répondent 404.

## Éléments non réalisables sans accès de l'éditeur

- Identifiants Shopify (`SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`) et URL HTTPS publique.
- Adresse de support et nom de l'éditeur (`SUPPORT_EMAIL`, `APP_PUBLISHER`).
- Identifiants et autorisations développeur des régies publicitaires ; revue Meta et jeton développeur Google notamment.
- Configuration des forfaits dans le Partner Dashboard Shopify et autorisations de données protégées.
- Installation de Shopify CLI et compilation/déploiement des extensions : l'installation npm n'a pas pu être effectuée dans cet environnement, car l'accès réseau aux registres de paquets est indisponible.
- Tests de bout en bout sur une vraie boutique Shopify, de vrais comptes publicitaires et de vrais paiements.

## Conclusion

Le code a été corrigé sur les points réalisables localement et les tests disponibles passent. **Cette version n'est pas certifiée prête pour la production ni pour la soumission Shopify App Store** tant que les configurations et essais externes listés ci-dessus ne sont pas réalisés.
