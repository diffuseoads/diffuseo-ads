"""Facturation Shopify (Billing API) : forfaits payants Starter, Pro et Business.

- Abonnements récurrents créés avec appSubscriptionCreate, facturés par Shopify sur la facture du marchand.
- Paiement mensuel (EVERY_30_DAYS) ou annuel (ANNUAL, 17 % de remise).
- Trois jours d'accès gratuit sur demande, sans créer d'abonnement Shopify.
- Le budget publicitaire n'est pas facturé par l'app : il est payé directement à chaque régie.
"""
import json
import math
import time
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote, urlsplit

import app_config as cfg
import store
import saas_auth
import saas_stripe

CURRENCY = 'USD'
TRIAL_DAYS = 0  # aucun essai attaché à un abonnement payant Shopify
FREE_ACCESS_DAYS = 3
ANNUAL_DISCOUNT = 17  # %
SYNC_EVERY = 600  # secondes entre deux relectures de l'abonnement chez Shopify
NAME_PREFIX = 'Diffuséo Ads '
OLD_PREFIXES = ('Autopilote Ads ',)  # abonnements créés avant le changement de nom
ORDER = ('free', 'starter', 'pro', 'business')  # offres historiques, également utilisées par le SaaS
SPECIALIST_PLANS = ('analytics_pro', 'creative_ai')
SPECIALIST_FLAG = 'ADS_SPECIALIST_PLANS'
SPECIALIST_TEST_SHOP = 'ADS_SPECIALIST_TEST_SHOP'


PLANS = {
    'free': {'name': 'Sans abonnement', 'monthly': 0, 'history_days': 7, 'providers': 1,
             'alerts': False, 'voice': False, 'export': False, 'priority_support': False,
             'features': ['Audience sur 7 jours', '1 régie publicitaire', 'Création d’annonces et de vidéos']},
    'starter': {'name': 'Starter', 'monthly': 19, 'history_days': 30, 'providers': 2,
                'alerts': True, 'voice': False, 'export': False, 'priority_support': False,
                'features': ['Audience sur 30 jours', 'Alertes de baisse des visiteurs', '2 régies publicitaires', 'Assistant IA : 30 requêtes par mois']},
    'pro': {'name': 'Pro', 'monthly': 49, 'history_days': 90, 'providers': 5,
            'alerts': True, 'voice': True, 'export': False, 'priority_support': False,
            'features': ['Audience sur 90 jours', '5 régies publicitaires', 'Vidéos avec voix off', 'Assistant IA : 300 requêtes par mois']},
    'business': {'name': 'Business', 'monthly': 99, 'history_days': 90, 'providers': 5,
                 'alerts': True, 'voice': True, 'export': True, 'priority_support': True,
                 'features': ['Tout le forfait Pro', 'Export CSV des visites', 'Assistant IA : 1 500 requêtes par mois', 'Support prioritaire sous 24 h']},
    'analytics_pro': {'name': 'Analytics Pro', 'display_name': 'Diffuséo Analytics Pro',
                      'monthly': 14.99, 'currency': 'EUR', 'history_days': 90, 'providers': 0,
                      'alerts': True, 'voice': False, 'export': True, 'priority_support': False,
                      'features': ['Audience sur 90 jours', 'Pays, villes, sources de trafic et appareils',
                                   'Pages et produits consultés, achats et conversions', 'Paniers abandonnés et alertes de baisse',
                                   'Export CSV des visites', 'Analyse uniquement, sans publication publicitaire']},
    'creative_ai': {'name': 'Creative IA', 'display_name': 'Diffuséo Creative IA',
                    'monthly': 19.99, 'currency': 'EUR', 'history_days': 0, 'providers': 0,
                    'alerts': False, 'voice': True, 'export': False, 'priority_support': False,
                    'features': ['Assistant IA local : 150 requêtes par mois', 'Génération d’annonces et de textes publicitaires',
                                 'Scénarios et vidéos avec voix off', 'Recommandations de ciblage et de budget',
                                 'Aperçu et export JSON des créations', 'Création uniquement, sans publication publicitaire']},
}
INTERVALS = {'monthly': 'EVERY_30_DAYS', 'annual': 'ANNUAL'}
PERIOD_DAYS = {'24h': 1, '7d': 7, '30d': 30, '90d': 90}


def is_specialist_test_shop(shop):
    # Un seul domaine exact, issu de la session Shopify authentifiée. Aucun wildcard.
    pilot = cfg.env(SPECIALIST_TEST_SHOP).lower().strip()
    return bool(pilot and cfg.SHOP_HOST.fullmatch(pilot) and shop == pilot)


def specialist_enabled(shop=None):
    # Catalogue public et production inchangés pendant le pilote.
    return cfg.env(SPECIALIST_FLAG) == '1' or is_specialist_test_shop(shop)


def offered_plans(shop=None, active_plan=None):
    if shop is not None and saas_auth.is_tenant(shop):
        return ORDER
    return ORDER + tuple(key for key in SPECIALIST_PLANS if specialist_enabled(shop) or key == active_plan)


def plan_currency(plan):
    return PLANS[plan].get('currency', CURRENCY)


def display_name(plan):
    return PLANS[plan].get('display_name', PLANS[plan]['name'])


def annual_price(plan):
    """Remise de 17 %. Prix USD historiques inchangés ; nouvelles offres EUR au centime."""
    if plan in SPECIALIST_PLANS:
        total = Decimal(str(PLANS[plan]['monthly'])) * 12 * (100 - ANNUAL_DISCOUNT) / 100
        return float(total.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
    return round(PLANS[plan]['monthly'] * 12 * (100 - ANNUAL_DISCOUNT) / 100)


def price(plan, interval):
    return annual_price(plan) if interval == 'annual' else PLANS[plan]['monthly']


def subscription_name(plan, interval):
    return NAME_PREFIX + PLANS[plan]['name'] + (' (annuel)' if interval == 'annual' else ' (mensuel)')


def parse_name(name):
    """« Diffuséo Ads Pro (annuel) » -> ('pro', 'annual')."""
    if not isinstance(name, str):
        return None, None
    prefix = next((p for p in (NAME_PREFIX,) + OLD_PREFIXES if name.startswith(p)), None)
    if prefix is None:
        return None, None
    rest = name[len(prefix):]
    interval = 'annual' if rest.endswith('(annuel)') else 'monthly'
    label = rest.rsplit(' (', 1)[0].strip()
    plan = next((key for key, conf in PLANS.items() if conf['name'] == label and key != 'free'), None)
    return plan, (interval if plan else None)


def trial_days_left(shop, now=None):
    now = time.time() if now is None else now
    if not TRIAL_DAYS:
        return 0
    started = store.trial_started(shop)
    if started is None:
        return TRIAL_DAYS
    return max(0, TRIAL_DAYS - math.floor(max(0.0, now - started) / 86400))  # jours entamés offerts


def _local_shop(shop):
    import shopify_catalog
    return shop == shopify_catalog.LOCAL_SHOP


def default_plan(shop):
    if _local_shop(shop):
        demo = cfg.env('BILLING_DEMO_PLAN') or 'business'
        return demo if demo in PLANS else 'business'
    return 'free'


def current(shop):
    """Forfait en cache (aucun appel réseau). Utilisé pour appliquer les limites."""
    row = saas_stripe.current(shop) if saas_auth.is_tenant(shop) else store.get_billing(shop)
    if not row or row['plan'] not in PLANS or row['status'] not in ('ACTIVE', 'DEMO'):
        plan = default_plan(shop)
        return {'plan': plan, 'interval': 'monthly' if plan != 'free' else None, 'status': 'NONE' if not row else row['status'],
                'subscription_id': None, 'test': False, 'trial_ends': None, 'period_end': None}
    return row


def free_access(shop, now=None):
    now = time.time() if now is None else now
    if saas_auth.is_tenant(shop):
        account = saas_auth.row_for(shop)
        if not account or account['risk_hold']:
            return {'days': FREE_ACCESS_DAYS, 'ends_at': None, 'active': False, 'available': False}
    started = store.free_access_started(shop)
    ends = started + FREE_ACCESS_DAYS * 86400 if started is not None else None
    return {'days': FREE_ACCESS_DAYS, 'ends_at': ends, 'active': ends is not None and now < ends,
            'available': started is None and not _local_shop(shop) and current(shop)['plan'] == 'free'}


def subscribed(shop):
    """Vrai si la boutique a accès à l'application, avec un forfait, un accès gratuit ou en démonstration."""
    return current(shop)['plan'] != 'free' or free_access(shop)['active']


GATE_PREFIXES = ('/api/analytics', '/api/conn', '/api/campaigns', '/api/ai', '/voice')
LOCK_MESSAGE = 'Activez votre accès gratuit s’il est disponible ou choisissez un forfait pour continuer.'


SPECIALIST_LOCK = 'Cette fonctionnalité n’est pas incluse dans votre forfait spécialisé. Choisissez un forfait complet pour y accéder.'


def specialist_path_allowed(plan, path):
    # Le marchand doit pouvoir révoquer une connexion existante après un changement de forfait.
    if path.startswith('/api/conn') and path.endswith('/disconnect'):
        return True
    if plan == 'analytics_pro':
        return path.startswith('/api/analytics')
    if plan == 'creative_ai':
        return path.startswith(('/api/ai', '/voice'))
    return True


def gate(handler, shop, id_token=None):
    """Bloque (402) toute utilisation sans accès actif. Retourne True si la requête a été refusée."""
    path = urlsplit(handler.path).path
    if not path.startswith(GATE_PREFIXES) or not shop:
        return False
    if saas_auth.is_tenant(shop):
        try:
            ensure_synced(shop)
        except Exception:
            pass
    if not subscribed(shop):
        try:  # le webhook peut ne pas être encore arrivé : on interroge Shopify une fois
            ensure_synced(shop, id_token)
        except Exception:
            pass
    if subscribed(shop):
        plan = current(shop)['plan']
        if plan in SPECIALIST_PLANS and not specialist_path_allowed(plan, path):
            body = json.dumps({'error': SPECIALIST_LOCK, 'upgrade': 'starter'}, ensure_ascii=False).encode()
            handler.reply(403, body, 'application/json')
            return True
        return False
    body = json.dumps({'error': LOCK_MESSAGE, 'subscription_required': True}, ensure_ascii=False).encode()
    handler.reply(402, body, 'application/json')
    return True


def limits(shop):
    plan = current(shop)['plan']
    return {'plan': plan, **{k: v for k, v in PLANS[plan].items() if k not in ('features',)}}


def required_plan(feature, value=None):
    """Premier forfait qui débloque une fonctionnalité (pour le message d'invitation)."""
    for key in ORDER:
        conf = PLANS[key]
        if feature == 'history_days' and conf['history_days'] >= (value or 0):
            return key
        if feature == 'providers' and conf['providers'] >= (value or 0):
            return key
        if feature in ('alerts', 'voice', 'export') and conf[feature]:
            return key
    return 'business'


def period_allowed(shop, period):
    return PERIOD_DAYS.get(period, 7) <= limits(shop)['history_days']


# ---- Shopify Billing API -----------------------------------------------------------

SUBSCRIPTIONS_QUERY = '''{ currentAppInstallation { activeSubscriptions { id name status test trialDays createdAt
  currentPeriodEnd lineItems { plan { pricingDetails { __typename ... on AppRecurringPricing { interval
  price { amount currencyCode } } } } } } } }'''

CREATE_MUTATION = '''mutation AppSubscriptionCreate($name: String!, $returnUrl: URL!,
  $lineItems: [AppSubscriptionLineItemInput!]!, $trialDays: Int, $test: Boolean,
  $replacementBehavior: AppSubscriptionReplacementBehavior) {
  appSubscriptionCreate(name: $name, returnUrl: $returnUrl, lineItems: $lineItems, trialDays: $trialDays,
    test: $test, replacementBehavior: $replacementBehavior) {
    userErrors { field message } confirmationUrl appSubscription { id status } } }'''

CANCEL_MUTATION = '''mutation AppSubscriptionCancel($id: ID!, $prorate: Boolean) {
  appSubscriptionCancel(id: $id, prorate: $prorate) { userErrors { field message } appSubscription { id status } } }'''

DEV_STORE_QUERY = '{ shop { plan { partnerDevelopment } } }'
BILLING_CURRENCY_QUERY = '{ shopBillingPreferences { currency } }'


class PlanUnavailable(ValueError):
    pass


def _graphql(shop, query, variables=None, id_token=None):
    import shopify_catalog  # import tardif : shopify_catalog importe la configuration Shopify
    return shopify_catalog.graphql(shop, query, variables, id_token=id_token)


def _timestamp(value):
    if not value:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def sync(shop, id_token=None, now=None):
    """Relit l'abonnement actif chez Shopify et met le cache à jour."""
    now = time.time() if now is None else now
    data = _graphql(shop, SUBSCRIPTIONS_QUERY, id_token=id_token)
    subscriptions = ((data.get('currentAppInstallation') or {}).get('activeSubscriptions')) or []
    chosen = None
    for sub in subscriptions:
        plan, interval = parse_name(sub.get('name'))
        if plan and sub.get('status') == 'ACTIVE':
            details = ((sub.get('lineItems') or [{}])[0].get('plan') or {}).get('pricingDetails') or {}
            if details.get('interval') == 'ANNUAL':
                interval = 'annual'
            elif details.get('interval') == 'EVERY_30_DAYS':
                interval = 'monthly'
            chosen = (plan, interval, sub)
            break
    if not chosen:
        store.save_billing(shop, 'free', None, 'NONE', None, False, None, None, now)
        return current(shop)
    plan, interval, sub = chosen
    created = _timestamp(sub.get('createdAt')) or now
    trial = int(sub.get('trialDays') or 0)
    if trial > 0:
        store.start_trial(shop, created)  # n'écrase jamais une date d'essai plus ancienne
    trial_ends = created + trial * 86400 if trial > 0 else None
    store.save_billing(shop, plan, interval, 'ACTIVE', sub.get('id'), bool(sub.get('test')), trial_ends,
                       _timestamp(sub.get('currentPeriodEnd')), now)
    return current(shop)


def ensure_synced(shop, id_token=None, force=False, now=None):
    now = time.time() if now is None else now
    if saas_auth.is_tenant(shop):
        row = store.get_billing(shop)
        if force or not row or now - (row['synced_at'] or 0) > SYNC_EVERY:
            saas_stripe.sync(shop)
        return current(shop)
    if _local_shop(shop):
        return current(shop)
    row = store.get_billing(shop)
    if force or not row or row['stale'] or now - (row['synced_at'] or 0) > SYNC_EVERY:
        return sync(shop, id_token, now)
    return row


def test_charges(shop, id_token=None):
    """Charges de test sur les boutiques de développement (obligatoire), réelles ailleurs.

    SHOPIFY_BILLING_TEST=1 force le mode test, =0 le désactive."""
    if is_specialist_test_shop(shop):
        # Même le retour au forfait historique reste un test. Ne jamais autoriser
        # une charge réelle sur le pilote, même si SHOPIFY_BILLING_TEST=0.
        data = _graphql(shop, DEV_STORE_QUERY, id_token=id_token)
        if ((data.get('shop') or {}).get('plan') or {}).get('partnerDevelopment') is not True:
            raise PlanUnavailable('La boutique pilote doit être une boutique Shopify de développement.')
        return True
    forced = cfg.env('SHOPIFY_BILLING_TEST')
    if forced in ('0', '1'):
        return forced == '1'
    data = _graphql(shop, DEV_STORE_QUERY, id_token=id_token)
    return bool(((data.get('shop') or {}).get('plan') or {}).get('partnerDevelopment'))


def return_url(shop):
    store_name = shop.split('.', 1)[0]
    handle = cfg.env('SHOPIFY_APP_HANDLE') or cfg.SHOPIFY_API_KEY
    return f'https://admin.shopify.com/store/{quote(store_name)}/apps/{quote(handle)}?billing=retour'


def subscribe(shop, plan, interval, id_token=None, now=None):
    """Retourne {'confirmation_url': …} (Shopify) ou {'ok': True, 'plan': …} (changement immédiat)."""
    now = time.time() if now is None else now
    if plan not in PLANS or (plan != 'free' and interval not in INTERVALS):
        raise ValueError('Forfait inconnu.')
    if plan in SPECIALIST_PLANS:
        if saas_auth.is_tenant(shop) or not specialist_enabled(shop):
            raise PlanUnavailable('Ce forfait spécialisé n’est pas disponible pour ce compte.')
    if _local_shop(shop):  # démonstration locale : aucun paiement
        store.save_billing(shop, plan, interval if plan != 'free' else None, 'DEMO', None, True,
                           None, None, now)
        return {'ok': True, 'plan': plan, 'demo': True}
    active = ensure_synced(shop, id_token, force=True, now=now)
    if plan == 'free':
        if active.get('subscription_id'):
            result = _graphql(shop, CANCEL_MUTATION, {'id': active['subscription_id'], 'prorate': False},
                              id_token=id_token)['appSubscriptionCancel']
            if result.get('userErrors'):
                raise ValueError('; '.join(e.get('message', '') for e in result['userErrors']))
        store.save_billing(shop, 'free', None, 'NONE', None, False, None, None, now)
        return {'ok': True, 'plan': 'free'}
    legacy_trial = bool(active.get('trial_ends')) and not TRIAL_DAYS  # ancien essai gratuit : recréer sans essai
    if active['plan'] == plan and active.get('interval') == interval and active.get('subscription_id') and not legacy_trial:
        return {'ok': True, 'plan': plan, 'unchanged': True}
    if plan in SPECIALIST_PLANS:
        # Ne jamais convertir silencieusement le prix approuvé en euros.
        preferences = _graphql(shop, BILLING_CURRENCY_QUERY, id_token=id_token)
        currency = (preferences.get('shopBillingPreferences') or {}).get('currency')
        if currency != 'EUR':
            raise PlanUnavailable('Ce forfait est disponible lorsque Shopify facture votre boutique en EUR.')
    line = {'plan': {'appRecurringPricingDetails': {
        'price': {'amount': float(price(plan, interval)), 'currencyCode': plan_currency(plan)},
        'interval': INTERVALS[interval]}}}
    variables = {'name': subscription_name(plan, interval), 'returnUrl': return_url(shop), 'lineItems': [line],
                 'trialDays': trial_days_left(shop, now), 'test': test_charges(shop, id_token),
                 'replacementBehavior': 'STANDARD'}
    result = _graphql(shop, CREATE_MUTATION, variables, id_token=id_token)['appSubscriptionCreate']
    if result.get('userErrors'):
        raise ValueError('; '.join(e.get('message', '') for e in result['userErrors']))
    url = result.get('confirmationUrl') or ''
    host = (urlsplit(url).hostname or '').lower()
    if urlsplit(url).scheme != 'https' or not (host == 'admin.shopify.com' or host.endswith('.myshopify.com')):
        raise ValueError('Adresse de confirmation Shopify invalide.')
    return {'confirmation_url': url}


def handle_webhook(shop, payload, now=None):
    """app_subscriptions/update : met le cache à jour et force une relecture complète."""
    sub = payload.get('app_subscription') if isinstance(payload, dict) else None
    if not isinstance(sub, dict) or not cfg.SHOP_HOST.fullmatch(shop or ''):
        return False
    plan, interval = parse_name(sub.get('name'))
    status = str(sub.get('status', '')).upper()
    row = store.get_billing(shop)
    sub_id = sub.get('admin_graphql_api_id')
    if status == 'ACTIVE' and plan:
        store.save_billing(shop, plan, interval or (row or {}).get('interval'), 'ACTIVE', sub_id,
                           bool((row or {}).get('test')), (row or {}).get('trial_ends'), (row or {}).get('period_end'),
                           0, stale=True)
    elif row and row.get('subscription_id') == sub_id and status in ('CANCELLED', 'DECLINED', 'EXPIRED', 'FROZEN'):
        store.save_billing(shop, 'free', None, status, None, False, None, None, 0, stale=True)
    else:
        store.mark_billing_stale(shop)
    return True


# ---- Routes ---------------------------------------------------------------------

def plan_features(plan, export_only):
    features = PLANS[plan]['features']
    if not export_only:
        return features
    return [feature for feature in features if not feature.endswith(('régie publicitaire', 'régies publicitaires'))]


def saas_features(plan):
    conf = PLANS[plan]
    features = ['Création et export manuel des annonces', f"Jusqu’à {conf['providers']} régies connectées selon autorisations"]
    if plan in ('starter','pro','business'):
        features.append('Assistant IA : '+{'starter':'30','pro':'300','business':'1 500'}[plan]+' requêtes par mois')
    if conf['voice']:
        features.append('Vidéos avec voix off')
    if conf['priority_support']:
        features.append('Support prioritaire sous 24 h')
    return features


def payload(shop, now=None):
    now = time.time() if now is None else now
    state = current(shop)
    plans = []
    for key in offered_plans(shop, state['plan']):
        conf = PLANS[key]
        plans.append({'id': key, 'name': display_name(key), 'currency': plan_currency(key),
                      'specialist': key in SPECIALIST_PLANS, 'available': key not in SPECIALIST_PLANS or specialist_enabled(shop),
                      'monthly': conf['monthly'], 'annual': annual_price(key),
                      'annual_monthly': round(annual_price(key) / 12, 2), 'features': saas_features(key) if saas_auth.is_tenant(shop) else plan_features(key, cfg.shopify_export_only(shop)),
                      'history_days': conf['history_days'], 'providers': conf['providers'],
                      'alerts': conf['alerts'], 'voice': conf['voice'], 'export': conf['export']})
    trial_ends = state.get('trial_ends')
    return {'plan': state['plan'], 'interval': state.get('interval'), 'status': state['status'],
            'test': bool(state.get('test')), 'trial_ends': trial_ends,
            'in_trial': bool(trial_ends and trial_ends > now), 'legacy_trial': bool(trial_ends) and not TRIAL_DAYS, 'trial_days_left': trial_days_left(shop, now),
            'trial_days': TRIAL_DAYS, 'free_access': free_access(shop, now), 'annual_discount': ANNUAL_DISCOUNT, 'currency': CURRENCY,
            'period_end': state.get('period_end'), 'demo': _local_shop(shop), 'plans': plans,
            'limits': limits(shop)}


def public_plan_catalog():
    """Tarifs publics uniquement : jamais d'état d'abonnement ni de données de boutique."""
    plans = []
    for key in offered_plans():
        if key == 'free':
            continue
        conf = PLANS[key]
        annual = annual_price(key)
        plans.append({
            'id': key, 'name': display_name(key), 'currency': plan_currency(key),
            'specialist': key in SPECIALIST_PLANS, 'available': True,
            'monthly': conf['monthly'], 'annual': annual,
            'annual_monthly': round(annual / 12, 2),
            'features': plan_features(key, cfg.env('SHOPIFY_EXPORT_ONLY') == '1'),
        })
    return {'plans': plans, 'free_access_days': FREE_ACCESS_DAYS, 'annual_discount': ANNUAL_DISCOUNT, 'currency': CURRENCY}


def route(handler, method):
    path = urlsplit(handler.path).path
    if not path.startswith('/api/billing'):
        return False
    # Catalogue tarifaire public en lecture seule. La souscription et l'état
    # de la boutique restent exclusivement accessibles via jeton Shopify valide.
    if path == '/api/billing/plans' and method == 'GET':
        handler.reply(200, json.dumps(public_plan_catalog(), ensure_ascii=False).encode(), 'application/json')
        return True
    import shopify_catalog
    if method == 'POST' and not cfg.origin_ok(handler.headers):
        handler.error_json(403, 'Origine non autorisée.')
        return True
    shop, id_token = shopify_catalog.authenticate(handler)
    if not shop:
        handler.error_json(401, 'Session Shopify invalide ou expirée.')
        return True
    try:
        if path == '/api/billing' and method == 'GET':
            force = 'refresh=1' in (urlsplit(handler.path).query or '')
            ensure_synced(shop, id_token, force=force)
            handler.reply(200, json.dumps(payload(shop), ensure_ascii=False).encode(), 'application/json')
            return True
        if path == '/api/billing/free-access' and method == 'POST':
            ensure_synced(shop, id_token, force=True)
            access = free_access(shop)
            if not (access['available'] or access['active']):
                handler.error_json(409, 'L’accès gratuit a déjà été utilisé ou un forfait est actif.')
                return True
            if access['available']:
                store.start_free_access(shop, time.time())
            handler.reply(200, json.dumps(payload(shop), ensure_ascii=False).encode(), 'application/json')
            return True
        if path == '/api/billing/subscribe' and method == 'POST':
            try:
                size = int(handler.headers.get('Content-Length') or 0)
                body = json.loads(handler.rfile.read(size)) if 0 < size <= 1024 else {}
            except (ValueError, UnicodeError):
                body = {}
            plan = body.get('plan') if isinstance(body, dict) else None
            interval = body.get('interval') if isinstance(body, dict) else None
            if plan not in PLANS or (plan != 'free' and interval not in INTERVALS):
                handler.error_json(400, 'Forfait inconnu.')
                return True
            if plan in SPECIALIST_PLANS and (saas_auth.is_tenant(shop) or not specialist_enabled(shop)):
                raise PlanUnavailable('Ce forfait spécialisé n’est pas disponible pour ce compte.')
            if saas_auth.is_tenant(shop):
                if plan == 'free':
                    raise ValueError('Utilisez le portail client pour gérer votre abonnement.')
                result = {'confirmation_url': saas_stripe.checkout(shop, plan, interval)}
            else:
                result = subscribe(shop, plan, interval, id_token)
            result['billing'] = payload(shop)
            handler.reply(200, json.dumps(result, ensure_ascii=False).encode(), 'application/json')
            return True
    except PlanUnavailable as error:
        handler.error_json(409, str(error))
        return True
    except PermissionError as error:
        handler.error_json(401, str(error))
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        handler.error_json(502, 'Facturation indisponible. Réessayez dans un instant.')
        return True
    except Exception:
        if not saas_auth.is_tenant(shop):
            raise
        handler.error_json(503, 'Facturation Stripe temporairement indisponible.')
        return True
    handler.error_json(404, 'Route inconnue.')
    return True
