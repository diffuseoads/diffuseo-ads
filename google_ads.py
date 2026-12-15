"""Create and verify paused Search campaigns in the isolated Google Ads review account."""

import hashlib
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit

import app_config as cfg
import connectors
import store
from shopify_catalog import authenticate


PATH = '/api/campaigns/google'
ACCOUNT_ID = re.compile(r'[0-9]{10}')
CAMPAIGN_ID = re.compile(r'[0-9]{1,20}')


class GoogleError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def account_settings(shop):
    connection = store.get_connection(shop, 'google') or {}
    account = (cfg.env('GOOGLE_REVIEW_CUSTOMER_ID') or connection.get('selected') or '').replace('-', '')
    manager = cfg.env('GOOGLE_REVIEW_LOGIN_CUSTOMER_ID').replace('-', '')
    return connection, account, manager


def call(account, manager, token, method, data):
    headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json',
               'developer-token': cfg.secret('GOOGLE_DEVELOPER_TOKEN')}
    if manager and manager != account:
        headers['login-customer-id'] = manager
    version = connectors.param('google', 'version')
    url = f'https://googleads.googleapis.com/{version}/customers/{account}/googleAds:{method}'
    return connectors.request_json(url, json.dumps(data).encode(), headers, 'POST')


def search(account, manager, token, query):
    return call(account, manager, token, 'search', {'query': query}).get('results', [])


def connection_for_test(shop):
    if not connectors.configured('google') or not cfg.secret('GOOGLE_DEVELOPER_TOKEN'):
        raise GoogleError('Les identifiants développeur Google Ads sont incomplets.', 409)
    connection, account, manager = account_settings(shop)
    if not connection.get('access_token') or connection.get('status') == 'reconnexion':
        raise GoogleError('Connectez le compte Google Ads de test.', 409)
    if not ACCOUNT_ID.fullmatch(account) or (manager and not ACCOUNT_ID.fullmatch(manager)):
        raise GoogleError('Sélectionnez un compte client Google Ads de test valide.', 409)
    token = connectors.valid_token(shop, 'google')
    if not token:
        raise GoogleError('Reconnectez le compte Google Ads de test.', 409)
    rows = search(account, manager, token, 'SELECT customer.id, customer.test_account, '
                  'customer.manager, customer.currency_code FROM customer LIMIT 1')
    customer = rows[0].get('customer', {}) if rows else {}
    if str(customer.get('id')) != account or customer.get('testAccount') is not True:
        raise GoogleError('Google doit confirmer que le compte client est un compte de test.', 403)
    if customer.get('manager') is True or customer.get('currencyCode') != 'EUR':
        raise GoogleError('Choisissez un compte client Google Ads de test en EUR.', 409)
    return account, manager, token


def text(value, limit):
    if not isinstance(value, str):
        return ''
    result = ' '.join(value.split())
    return result if len(result) <= limit else ''


def validate(body):
    name = text(body.get('name'), 100)
    budget = body.get('budget_cents')
    countries = body.get('countries')
    if not name or type(budget) is not int or not 100 <= budget <= 5000:
        raise GoogleError('Saisissez un nom et un budget Google compris entre 1 € et 50 € par jour.')
    if not isinstance(countries, list) or not 1 <= len(countries) <= 250 or not all(
        isinstance(code, str) and re.fullmatch(r'[A-Z]{2}', code) for code in countries
    ):
        raise GoogleError('Choisissez des pays valides pour Google Ads.')
    if body.get('non_political') is not True:
        raise GoogleError('Confirmez que cette annonce ne contient pas de publicité politique dans l’UE.')
    link = body.get('link')
    if not isinstance(link, str) or len(link) > 2048:
        raise GoogleError('Ajoutez un lien HTTPS valide vers le produit.')
    try:
        url = urlsplit(link)
    except ValueError:
        raise GoogleError('Ajoutez un lien HTTPS valide vers le produit.') from None
    if url.scheme != 'https' or not url.hostname or url.username or url.password or any(c.isspace() for c in link):
        raise GoogleError('Ajoutez un lien HTTPS valide vers le produit.')
    result = {'name': name, 'budget_cents': budget, 'countries': sorted(set(countries)), 'link': link}
    for field, count, limit, label in (('headlines', 3, 30, '3 titres de 30 caractères chacun'),
                                       ('descriptions', 2, 90, '2 descriptions de 90 caractères chacune')):
        raw = body.get(field)
        values = [text(value, limit) for value in raw] if isinstance(raw, list) and len(raw) == count else []
        if not values or not all(values) or len({value.casefold() for value in values}) != count:
            raise GoogleError(f'Ajoutez {label}, tous différents.')
        result[field] = values
    keyword = text(body.get('keyword'), 80)
    if not keyword or len(keyword.split()) > 10:
        raise GoogleError('Ajoutez un mot-clé Google de 1 à 10 mots, 80 caractères maximum.')
    result['keyword'] = keyword
    return result


def countries_to_targets(account, manager, token, countries):
    codes = ', '.join(f"'{code}'" for code in countries)
    rows = search(account, manager, token, 'SELECT geo_target_constant.resource_name, '
                  'geo_target_constant.country_code FROM geo_target_constant '
                  f"WHERE geo_target_constant.country_code IN ({codes}) "
                  "AND geo_target_constant.target_type = 'Country' AND geo_target_constant.status = ENABLED")
    targets = {row['geoTargetConstant']['countryCode']: row['geoTargetConstant']['resourceName'] for row in rows}
    if any(code not in targets for code in countries):
        raise GoogleError('Google Ads ne reconnaît pas un des pays sélectionnés.')
    return [targets[code] for code in countries]


def operations(account, name, spec, targets):
    prefix = f'customers/{account}'
    budget = f'{prefix}/campaignBudgets/-1'
    campaign = f'{prefix}/campaigns/-2'
    group = f'{prefix}/adGroups/-3'
    amount = spec['budget_cents'] * 10000
    return [
        {'campaignBudgetOperation': {'create': {
            'resourceName': budget, 'name': name + ' - Budget', 'deliveryMethod': 'STANDARD',
            'amountMicros': str(amount), 'explicitlyShared': False}}},
        {'campaignOperation': {'create': {
            'resourceName': campaign, 'name': name, 'status': 'PAUSED', 'advertisingChannelType': 'SEARCH',
            'manualCpc': {}, 'campaignBudget': budget,
            'containsEuPoliticalAdvertising': 'DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING',
            'geoTargetTypeSetting': {'positiveGeoTargetType': 'PRESENCE'},
            'networkSettings': {'targetGoogleSearch': True, 'targetSearchNetwork': False,
                                'targetContentNetwork': False, 'targetPartnerSearchNetwork': False}}}},
        {'adGroupOperation': {'create': {
            'resourceName': group, 'name': 'Recherche', 'campaign': campaign,
            'status': 'ENABLED', 'type': 'SEARCH_STANDARD', 'cpcBidMicros': str(amount // 10)}}},
        *[{'campaignCriterionOperation': {'create': {'campaign': campaign, 'location': {'geoTargetConstant': target}}}}
          for target in targets],
        {'adGroupCriterionOperation': {'create': {
            'adGroup': group, 'status': 'ENABLED', 'keyword': {'text': spec['keyword'], 'matchType': 'PHRASE'}}}},
        {'adGroupAdOperation': {'create': {'adGroup': group, 'status': 'PAUSED', 'ad': {
            'finalUrls': [spec['link']], 'responsiveSearchAd': {
                'headlines': [{'text': value} for value in spec['headlines']],
                'descriptions': [{'text': value} for value in spec['descriptions']]}}}}},
    ]


def lookup_campaign(account, manager, token, name):
    literal = "'" + name.replace('\\', '\\\\').replace("'", "\\'") + "'"
    rows = search(account, manager, token, 'SELECT campaign.id, campaign.name, campaign.status FROM campaign '
                  f'WHERE campaign.name = {literal} AND campaign.status != REMOVED LIMIT 2')
    if len(rows) > 1:
        raise GoogleError('Plusieurs campagnes correspondent à ce brouillon. Vérifiez le compte Google Ads de test.', 409)
    return rows[0].get('campaign') if rows else None


def save_verified(shop, account, campaign):
    campaign_id = str(campaign.get('id', ''))
    if not CAMPAIGN_ID.fullmatch(campaign_id) or campaign.get('status') != 'PAUSED':
        raise GoogleError('Google Ads n’a pas confirmé le statut En pause de cette campagne.', 409)
    record = {'provider': 'google', 'campaign_id': campaign_id, 'account': account, 'status': 'PAUSED',
              'name': campaign['name'], 'currency': 'EUR', 'test_account': True,
              'manager_url': 'https://ads.google.com/aw/campaigns'}
    store.save_campaign(shop, record)
    return record


def create_campaign(shop, body):
    spec = validate(body)
    account, manager, token = connection_for_test(shop)
    digest = hashlib.sha256(json.dumps([shop, spec], sort_keys=True).encode()).hexdigest()[:16]
    name = f'Diffuséo Test {digest} - {spec["name"]}'
    existing = lookup_campaign(account, manager, token, name)
    if existing:
        return save_verified(shop, account, existing)
    targets = countries_to_targets(account, manager, token, spec['countries'])
    payload = {'mutateOperations': operations(account, name, spec, targets), 'partialFailure': False}
    call(account, manager, token, 'mutate', {**payload, 'validateOnly': True})
    try:
        call(account, manager, token, 'mutate', payload)
    except (OSError, ValueError) as error:
        # A concurrent click or an interrupted response can coexist with a successful mutation.
        existing = lookup_campaign(account, manager, token, name)
        if existing:
            return save_verified(shop, account, existing)
        if isinstance(error, HTTPError) and 400 <= error.code < 500 and error.code not in (408, 429):
            raise
        raise GoogleError('Résultat Google incertain. Vérifiez le même brouillon sans modifier ses paramètres.', 502) from None
    confirmed = lookup_campaign(account, manager, token, name)
    if not confirmed:
        raise GoogleError('Google a reçu la demande. Vérifiez de nouveau le même brouillon pour obtenir son identifiant.', 502)
    return save_verified(shop, account, confirmed)


def route(handler, method):
    if urlsplit(handler.path).path != PATH:
        return False
    if method == 'POST' and not cfg.origin_ok(handler.headers):
        handler.error_json(403, 'Origine non autorisée.')
        return True
    shop, _ = authenticate(handler)
    if not shop or cfg.shopify_export_only(shop) or not cfg.google_review_shop(shop):
        handler.error_json(404, 'Cette régie est indisponible pour cette boutique.')
        return True
    try:
        if method == 'GET':
            connection, account, _ = account_settings(shop)
            payload = {
                'connected': bool(connection.get('access_token') and connection.get('status') != 'reconnexion'),
                'selected': account if ACCOUNT_ID.fullmatch(account) else None,
                'campaigns': [item for item in store.list_campaigns(shop) if item['provider'] == 'google'],
            }
        else:
            try:
                size = int(handler.headers.get('Content-Length', '0'))
                body = json.loads(handler.rfile.read(size)) if 0 < size <= 8192 else None
            except (ValueError, UnicodeError):
                body = None
            if not isinstance(body, dict):
                raise GoogleError('Demande Google Ads invalide ou trop volumineuse.')
            payload = {'campaign': create_campaign(shop, body)}
    except GoogleError as error:
        handler.error_json(error.status, str(error))
        return True
    except HTTPError as error:
        body = getattr(error, 'body', None)
        detail = body.get('error', {}) if isinstance(body, dict) else {}
        status_name = detail.get('status', '') if isinstance(detail, dict) else ''
        suffix = (f' ({status_name})' if isinstance(status_name, str) and
                  re.fullmatch(r'[A-Z_]{1,50}', status_name) else '')
        handler.error_json(502, 'Google Ads a refusé la demande de test' + suffix + '.')
        return True
    except (OSError, ValueError, TypeError, KeyError):
        handler.error_json(502, 'Impossible de vérifier le résultat auprès de Google Ads. Conservez le même brouillon.')
        return True
    handler.reply(200, json.dumps(payload, ensure_ascii=False).encode(), 'application/json')
    return True
