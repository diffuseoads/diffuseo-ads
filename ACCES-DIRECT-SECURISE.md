# Accès direct sécurisé aux connexions publicitaires

Cette fonctionnalité est **optionnelle et désactivée par défaut**. Elle ne modifie pas les connexions Shopify, les OAuth des régies ni la facturation.

## Fonctionnement

- Dans **Shopify Admin**, l'authentification App Bridge et le jeton Shopify continuent à fonctionner comme auparavant.
- Sur **app.diffuseoads.com**, le propriétaire se connecte avec son e-mail et son mot de passe, puis une session HTTP-only est délivrée pour huit heures.
- Cette session n'autorise **que les endpoints de connexion publicitaire** et n'accorde pas l'accès aux autres API réservées à Shopify.
- Le compte direct est lié à une **boutique Shopify déjà installée**, afin de conserver les quotas et l'abonnement de cette boutique.
- Les jetons des régies restent chiffrés dans la base actuelle, séparés par domaine de boutique.
- Un mot de passe seul ne donne pas accès à une boutique autre que celle explicitement configurée.

## Configuration Render

Dans le service `diffuseo-ads`, renseignez ces **trois nouvelles** variables :

| Clé | Valeur |
| --- | --- |
| `STANDALONE_LOGIN_EMAIL` | L'e-mail privé du propriétaire |
| `STANDALONE_SHOP_DOMAIN` | Domaine exact de la boutique installée, par exemple `ma-boutique.myshopify.com` |
| `STANDALONE_PASSWORD_SCRYPT` | Hachage scrypt du mot de passe privé (pas le mot de passe en clair) |

Pour générer le hachage **localement**, sur un ordinateur avec Python 3 et les dépendances du projet installées :

```bash
python -c "from getpass import getpass; from standalone_auth import make_password_hash; print(make_password_hash(getpass('Mot de passe (16 caractères min.) : ')))"
```

Ne partagez **ni mot de passe ni hachage** dans ce chat, GitHub ou une capture. Collez le hachage uniquement dans Render Environment. Les trois variables sont indispensables : si l'une manque, le formulaire reste désactivé.

N'ajoutez pas `ALLOW_STANDALONE=1` : c'est un ancien mode autonome de développement non authentifié, qui ne doit pas servir de solution à la production.

## Tests avant déploiement

```bash
python -m unittest discover -s tests -p 'test_standalone_auth.py' -v
python -m pytest -q
```

Vérifier sur une préproduction dotée d'une boutique de développement :

1. Sans session, `GET /api/connections` renvoie 401 et les boutons sont désactivés.
2. Mauvais mot de passe : 401 ; huit échecs depuis la même adresse dans quinze minutes : 429.
3. Bon mot de passe : cookie HttpOnly, SameSite Strict, Secure et huit heures de validité.
4. Le formulaire direct permet l'accès aux boutons de connexion et aux OAuth des régies.
5. Les requêtes d'écriture avec une origine tierce : 403.
6. La déconnexion invalide immédiatement la session.
7. Un Bearer Shopify invalide ne doit jamais pouvoir être compensé par un cookie autonome.
8. Shopify Admin continue à fonctionner sans utiliser le formulaire direct.
9. La facturation et les abonnements Shopify restent applicables.
10. Les anciens boutons « Tout connecter », les callbacks OAuth et le design mobile fonctionnent.

**Ne pas fusionner ni déployer en production avant ces tests et la configuration sécurisée.**
