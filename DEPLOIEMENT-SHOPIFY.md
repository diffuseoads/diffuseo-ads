# Déployer Diffuséo Ads v58 sur Shopify

La procédure utilise le service Docker Render fourni avec le projet avec une origine HTTPS dédiée à l’application. `app.diffuseoads.com` est un exemple à configurer chez votre hébergeur. Vous pouvez aussi utiliser l’adresse HTTPS `onrender.com` attribuée au service.

| Réglage | Valeur |
| --- | --- |
| Origine publique du serveur (`APP_URL`) | `https://app.diffuseoads.com` |
| URL de l’application et URL de redirection Shopify | `https://app.diffuseoads.com/shopify` |
| Contrôle de santé | `https://app.diffuseoads.com/healthz` |
| Politique de confidentialité | `https://app.diffuseoads.com/privacy` |
| Support | `https://app.diffuseoads.com/support` |
| Retour Meta | `https://app.diffuseoads.com/meta/callback` |

## 1. Préparer Shopify et l’hébergement

1. Créez ou ouvrez l’application Diffuséo Ads dans le [Dev Dashboard Shopify](https://dev.shopify.com/dashboard). Relevez le Client ID et le secret client.
2. Placez le contenu de ce dossier à la racine d’un dépôt Git et connectez ce dépôt à Render via **New → Blueprint**. Le fichier `render.yaml` utilise le Dockerfile et un disque persistant monté sur `/data`. Le service et le disque impliquent un forfait payant.
3. Renseignez les variables d’environnement chez l’hébergeur. Utilisez le Client ID pour `SHOPIFY_API_KEY`, le secret client pour `SHOPIFY_API_SECRET`, et renseignez `APP_PUBLISHER` et `SUPPORT_EMAIL`. Générez une clé Fernet `APP_ENCRYPTION_KEY` une fois et conservez-la pour les prochains déploiements.

```sh
python -m pip install -r requirements.txt
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Ajoutez temporairement `SHOPIFY_ALLOWED_SHOPS` avec le domaine `*.myshopify.com` exact de votre boutique de développement et `SHOPIFY_BILLING_TEST=1` pour l’essai de facturation. Gardez les secrets dans les variables de l’hébergeur ou dans un fichier local `.env` ignoré par Git.

## 2. Connecter le domaine

Renseignez `APP_URL` sur Render avec l’origine choisie, sans chemin. Pour un domaine personnalisé comme `app.diffuseoads.com`, ajoutez-le dans Render et configurez uniquement les enregistrements DNS de ce sous-domaine. Une fois le certificat émis, vérifiez que `/healthz` renvoie directement un statut 200 et le JSON `{"ok":true}`. La boutique utilise déjà `www.diffuseoads.com` et `diffuseoads.com`.

## 3. Déployer la configuration et les extensions Shopify

Dans ce dossier, copiez `.env.example` vers `.env` et renseignez les valeurs nécessaires au contrôle local, en particulier le Client ID de l’application cible. Puis lancez les commandes suivantes.

```sh
npm ci
npm run deploy
```

La commande génère `shopify.app.toml` depuis le Client ID et l’origine définis dans `.env`, puis vérifie que le serveur répond avant d’appeler Shopify CLI. Connectez-vous avec un compte qui a accès à l’application cible. La CLI publie la configuration et les extensions. Render héberge le serveur Python. Pour le contrôle de soumission App Store, lancez séparément `python verifier_soumission.py`.

## 4. Tester sur une boutique de développement

- Installez l’application, ouvrez-la dans Shopify Admin et importez un produit.
- Vérifiez les extensions de thème et le pixel, y compris le respect des choix de consentement. Vérifiez la navigation et lancez un abonnement en mode test.
- Pour Meta, ajoutez `META_CLIENT_ID`, `META_APP_SECRET` et `META_VERSION` dans l’environnement de l’hébergeur, enregistrez l’URL de retour dans Meta et connectez un compte autorisé. Créez d’abord une campagne en pause.
- Avant la soumission publique, vérifiez les autorisations Shopify et Meta, les webhooks, les pages publiques et la fiche App Store. Adaptez `SHOPIFY_ALLOWED_SHOPS` et `SHOPIFY_BILLING_TEST` à la distribution choisie.

## 5. Corriger « Vérifications automatisées des erreurs courantes » (webhooks)

Le serveur répond correctement aux webhooks de conformité : 200 avec une signature valide, 401 avec une signature invalide. Il faut cependant que la configuration soit publiée sur la bonne application et que le serveur utilise son secret.

1. Partner Dashboard → **Diffuséo Ads** → Configuration : copiez le **Client ID** et le **Client secret** de cette application.
2. Render → service `diffuseo-ads` → Environment : `SHOPIFY_API_KEY` = ce Client ID, `SHOPIFY_API_SECRET` = ce Client secret, puis redéployez.
3. GitHub → Settings → Secrets and variables → Actions → **Variables** : créez `SHOPIFY_API_KEY` avec ce Client ID. Le secret `SHOPIFY_SERVICE_ACCOUNT_TOKEN` (compte de service de l’organisation, permission Développement d’applis sur Diffuséo Ads) authentifie Shopify CLI 5.
4. GitHub → Actions → **Publier Diffuseo Ads sur Shopify** → Run workflow.
5. Partner Dashboard → Distribution → **Exécuter**.
