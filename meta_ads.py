"""Publication réelle des campagnes Meta (Facebook et Instagram) via la Marketing API.

Parcours : image -> campagne (budget quotidien de campagne) -> ensemble de publicités -> création -> publicité.
Tout est créé EN PAUSE : aucune dépense tant que le marchand n'a pas cliqué sur « Activer ».

- Autorisations Meta nécessaires : ads_management (création), ads_read (résultats), pages_show_list et
  pages_read_engagement (choix de la Page Facebook qui signe l'annonce). Elles exigent la revue d'application Meta
  avant l'ouverture au public ; en mode développement, elles fonctionnent pour les administrateurs de l'app Meta.
- Objectif pris en charge : Visites du site (OUTCOME_TRAFFIC, optimisation des clics sur le lien).
- UE : les champs bénéficiaire / payeur (DSA) sont obligatoires et transmis quand un pays de l'UE est ciblé.
- Les résultats affichés proviennent de l'API Insights de Meta (aucune valeur simulée).
"""
import base64
import binascii
import json
import logging
import re
import time
import math
import secrets
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit

import app_config as cfg
import connectors
import store
from shopify_catalog import authenticate

logger = logging.getLogger(__name__)
GRAPH = 'https://graph.facebook.com/'
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_BODY = 6 * 1024 * 1024
MAX_VIDEO_BYTES = 8 * 1024 * 1024
MAX_VIDEO_BODY = 12 * 1024 * 1024
MIN_DAILY_CENTS = 100       # 1,00 par jour : minimum de l'app, Meta peut exiger davantage
MAX_DAILY_CENTS = 1000000   # garde-fou contre une faute de frappe (10 000 par jour)
OBJECTIVES = {'traffic': ('OUTCOME_TRAFFIC', 'LINK_CLICKS')}
CTA = {'traffic': 'LEARN_MORE', 'sales': 'SHOP_NOW'}
PLACEMENTS = ('facebook', 'instagram')
# Devises sans sous-unité : Meta attend le montant en unités entières.
ZERO_DECIMAL = {'JPY', 'KRW', 'CLP', 'VND', 'ISK', 'HUF', 'TWD', 'COP', 'IDR', 'PYG', 'CRC', 'UGX'}
# Pays de l'UE et territoires associés (DSA) : bénéficiaire et payeur obligatoires.
DSA_COUNTRIES = set('AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE '
                    'GF GP MQ YT RE MF AX IC'.split())
COUNTRY = re.compile(r'[A-Z]{2}')
META_ID = re.compile(r'\d{1,30}')
FIELDS_INSIGHTS = 'spend,impressions,reach,clicks,inline_link_clicks,ctr,cpc,cpm,account_currency,actions,purchase_roas'
PERIODS = {'last_7d', 'last_30d', 'last_90d', 'maximum'}
REQUIRED_PERMISSIONS = {'ads_management', 'ads_read', 'pages_show_list', 'pages_read_engagement'}


def video_enabled():
    # Fonction à ouvrir uniquement après validation réelle de la régie.
    return cfg.env('META_VIDEO_ENABLED') == '1'


def activation_enabled():
    # Activation désactivée par défaut, y compris lors des validations de conformité.
    return cfg.env('META_ACTIVATION_ENABLED') == '1'



class MetaError(Exception):
    """Erreur présentable au marchand (message déjà rédigé)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def version():
    return connectors.param('meta', 'version')


def call(token, method, path, fields=None):
    """Appel Graph API. POST : champs encodés en formulaire (objets JSON sérialisés)."""
    url = GRAPH + version() + '/' + path.lstrip('/')
    headers = {'Authorization': 'Bearer ' + token}
    if method == 'GET':
        if fields:
            url += '?' + urlencode(fields)
        return connectors.request_json(url, headers=headers)
    data = urlencode({k: (json.dumps(v) if isinstance(v, (dict, list)) else str(v))
                      for k, v in (fields or {}).items()}).encode()
    headers['Content-Type'] = 'application/x-www-form-urlencoded'
    try:
        return connectors.request_json(url, data, headers, method)
    except HTTPError as error:
        operation = path.rsplit('/', 1)[-1]
        if operation in {'adimages', 'campaigns', 'adsets', 'adcreatives', 'ads'}:
            body = getattr(error, 'body', None)
            detail = body.get('error') if isinstance(body, dict) else None
            detail = detail if isinstance(detail, dict) else {}
            code = detail.get('code')
            subcode = detail.get('error_subcode')
            logger.warning('Meta campaign step=%s http=%d code=%s subcode=%s',
                           operation, error.code, code if type(code) is int else 'unknown',
                           subcode if type(subcode) is int else 'unknown')
        raise


def explain(error):
    """Traduit une erreur Meta en message clair pour le marchand."""
    if isinstance(error, MetaError):
        return error
    if isinstance(error, HTTPError):
        body = getattr(error, 'body', None) or {}
        detail = body.get('error') if isinstance(body, dict) else None
        detail = detail if isinstance(detail, dict) else {}
        code = detail.get('code')
        if code in (102, 190) or error.code == 401:
            return MetaError('Accès Meta expiré ou révoqué : reconnectez Meta dans Comptes publicitaires.', 409)
        if code in (10, 200, 294) or (isinstance(code, int) and 200 <= code < 300):
            return MetaError('Autorisation Meta insuffisante : reconnectez Meta et acceptez la gestion des '
                             'publicités (ads_management) et l’accès aux Pages.', 403)
        if code in (4, 17, 32, 613, 80004):
            return MetaError('Meta limite temporairement les demandes. Réessayez dans quelques minutes.', 429)
        message = detail.get('error_user_msg') or detail.get('message') or ''
        title = detail.get('error_user_title') or ''
        text = ' — '.join(part for part in (title, message) if part)[:400]
        return MetaError('Meta a refusé la demande' + (' : ' + text if text else '.'), 502)
    if isinstance(error, OSError):
        return MetaError('Meta est momentanément injoignable. Réessayez dans un instant.', 502)
    return MetaError('Réponse inattendue de Meta.', 502)


def sandbox_config(shop):
    """Configuration serveur, réservée à la boutique Shopify de développement désignée."""
    if not shop or shop != cfg.env('META_SANDBOX_SHOP') or not shop.endswith('.myshopify.com'):
        return None
    account = cfg.env('META_SANDBOX_ACCOUNT_ID')
    page_id = cfg.env('META_SANDBOX_PAGE_ID')
    page_name = cfg.env('META_SANDBOX_PAGE_NAME')
    token = cfg.secret('META_SANDBOX_TOKEN')
    if not (META_ID.fullmatch(account) and META_ID.fullmatch(page_id) and page_name and token):
        raise MetaError('La configuration du compte de test Meta est incomplète.', 409)
    return {'token': token, 'account': 'act_' + account, 'page': {'id': page_id, 'name': page_name},
            'instagram_id': cfg.env('META_SANDBOX_INSTAGRAM_ID')}


def connection(shop):
    """Retourne (jeton, compte publicitaire act_…, devise) ou lève MetaError."""
    if not connectors.configured('meta'):
        raise MetaError('Meta n’est pas configuré sur le serveur.', 409)
    token = connectors.valid_token(shop, 'meta')
    conn = store.get_connection(shop, 'meta')
    if not token or not conn or conn['access_token'] != token or not conn.get('meta_owner') or conn['status'] == 'reconnexion':
        raise MetaError('Connectez Meta dans Comptes publicitaires.', 409)
    account = next((a for a in conn['accounts'] if a['id'] == conn['selected']), None)
    if not account:
        raise MetaError('Choisissez le compte publicitaire Meta à utiliser.', 409)
    account_id = account['id'] if account['id'].startswith('act_') else 'act_' + account['id']
    if not re.fullmatch(r'act_\d{1,30}', account_id) or not re.fullmatch(r'[A-Z]{3}', str(account.get('currency') or '').upper()):
        raise MetaError('Compte Meta ou devise indisponible : actualisez vos comptes.', 409)
    return token, account_id, account['currency'].upper()


def _edge(token, path, fields):
    """Pagination bornée par curseur opaque ; ne suit jamais une URL fournie par la régie."""
    params = {'fields': fields, 'limit': 100}
    seen = set()
    for _ in range(connectors.MAX_PAGES):
        data = call(token, 'GET', path, params)
        rows = data.get('data')
        if not isinstance(rows, list):
            raise MetaError('Réponse Meta incomplète.', 502)
        yield from rows
        paging = data.get('paging') or {}
        after = (paging.get('cursors') or {}).get('after')
        if not paging.get('next'):
            return
        if not isinstance(after, str) or not after or after in seen or len(after) > 4096:
            raise MetaError('Pagination Meta incomplète. Réessayez.', 502)
        seen.add(after)
        params = {**params, 'after': after}
    raise MetaError('Trop de résultats Meta. Réduisez le périmètre du compte.', 409)


def permissions(token):
    return {row.get('permission') for row in _edge(token, 'me/permissions', 'permission,status')
            if row.get('status') == 'granted'}


def require_permissions(token):
    missing = REQUIRED_PERMISSIONS - permissions(token)
    if missing:
        raise MetaError('Permissions Meta manquantes : ' + ', '.join(sorted(missing)) +
                        '. Reconnectez Meta et vérifiez les autorisations.', 403)


def list_pages(token):
    return [{'id': str(p['id']), 'name': p.get('name') or str(p['id'])}
            for p in _edge(token, 'me/accounts', 'id,name') if META_ID.fullmatch(str(p.get('id', '')))]


def instagram_accounts(token, account):
    """Identités Instagram réellement associées au compte publicitaire sélectionné."""
    return [{'id': str(p['id']), 'name': p.get('username') or str(p['id'])}
            for p in _edge(token, account + '/connected_instagram_accounts', 'id,username')
            if META_ID.fullmatch(str(p.get('id', '')))]


def account_details(token, account, expected_currency):
    data = call(token, 'GET', account, {'fields': 'id,currency,account_status'})
    if (data.get('id') != account or data.get('account_status') != 1 or
            str(data.get('currency') or '').upper() != expected_currency):
        raise MetaError('Compte Meta désactivé ou devise modifiée. Actualisez la connexion.', 409)
    return data


def discovery(shop):
    sandbox = sandbox_config(shop)
    if sandbox:
        ig = sandbox.get('instagram_id')
        return {'pages': [sandbox['page']], 'instagram_accounts': [{'id': ig, 'name': ig}] if META_ID.fullmatch(ig or '') else [],
                'instagram_error': None, 'missing_permissions': [], 'currency': sandbox_connection(sandbox)[2], 'sandbox': True, 'video_enabled': False}
    token, account, currency = connection(shop)
    account_details(token, account, currency)
    missing = sorted(REQUIRED_PERMISSIONS - permissions(token))
    pages = list_pages(token) if 'pages_show_list' not in missing else []
    ig, error = [], None
    try:
        ig = instagram_accounts(token, account)
    except (MetaError, HTTPError, OSError, KeyError, TypeError, ValueError) as exc:
        # Un refus Instagram ne doit pas rendre Facebook indisponible.
        error = str(explain(exc))
    return {'pages': pages, 'instagram_accounts': ig, 'instagram_error': error,
            'missing_permissions': missing, 'currency': currency, 'sandbox': False, 'video_enabled': video_enabled()}


def amount_for(currency, cents):
    return cents // 100 if currency in ZERO_DECIMAL else cents


def decode_image(raw):
    """Image envoyée par le navigateur (data URL ou base64) : JPEG ou PNG, 4 Mo maximum."""
    if not isinstance(raw, str) or not raw:
        raise MetaError('Ajoutez une photo du produit (JPEG ou PNG) pour créer l’annonce.')
    if raw.startswith('data:'):
        raw = raw.split(',', 1)[-1]
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        raise MetaError('Image illisible.') from None
    if len(data) > MAX_IMAGE_BYTES:
        raise MetaError('Image trop lourde (4 Mo maximum).')
    if not (data.startswith(b'\xff\xd8\xff') or data.startswith(b'\x89PNG\r\n\x1a\n')):
        raise MetaError('Format d’image non pris en charge : utilisez JPEG ou PNG.')
    return data


def connection_owner(shop, token, account):
    conn = store.get_connection(shop,'meta')
    if conn and conn.get('access_token') == token and conn.get('selected') == account:
        return conn.get('meta_owner')
    return None


def video_context(shop):
    if not video_enabled() or sandbox_config(shop):
        raise MetaError('La publication vidéo Meta n’est pas encore activée.',403)
    token, account, currency = connection(shop)
    owner = connection_owner(shop,token,account)
    if not owner:
        raise MetaError('Reconnectez Meta.',409)
    return token, account, currency, owner


def decode_video(raw):
    if not isinstance(raw,str) or not raw or len(raw)>MAX_VIDEO_BODY:
        raise MetaError('Sélectionnez une vidéo MP4 de 8 Mo maximum.')
    if raw.startswith('data:video/mp4;base64,'):
        raw=raw.split(',',1)[1]
    try:
        data=base64.b64decode(raw,validate=True)
    except (ValueError,binascii.Error):
        raise MetaError('Vidéo illisible.') from None
    if not 16<=len(data)<=MAX_VIDEO_BYTES or data[4:8]!=b'ftyp':
        raise MetaError('Sélectionnez une vidéo MP4 de 8 Mo maximum.')
    return data


def upload_video(shop,raw):
    token, account, currency, owner = video_context(shop)
    data = decode_video(raw)
    try:
        require_permissions(token)
        account_details(token,account,currency)
        boundary='Diffuseo'+secrets.token_hex(24)
        multipart=(f'--{boundary}\r\nContent-Disposition: form-data; name="source"; filename="creative.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode() + data + f'\r\n--{boundary}--\r\n'.encode())
        result=connectors.request_json(GRAPH+version()+'/'+account+'/advideos',multipart,
                    {'Authorization':'Bearer '+token,'Content-Type':'multipart/form-data; boundary='+boundary},'POST')
        video_id=str(result.get('id') or '')
        if not META_ID.fullmatch(video_id):
            raise MetaError('Meta n’a pas confirmé le téléversement vidéo.',502)
        if not store.save_meta_video(shop,account,video_id,owner):
            raise MetaError('Connexion ou compte Meta modifié pendant le téléversement.',409)
        return {'video_id':video_id}
    except (MetaError,HTTPError,OSError,KeyError,TypeError,ValueError) as error:
        raise explain(error) from None


def video_status(shop,video_id,ctx=None):
    token, account, _, owner=ctx or video_context(shop)
    if not isinstance(video_id,str) or not META_ID.fullmatch(video_id) or not store.owns_meta_video(shop,account,video_id,owner):
        raise MetaError('Vidéo introuvable pour ce compte publicitaire et cette boutique.',404)
    try:
        result=call(token,'GET',video_id,{'fields':'id,status'})
        status=(result.get('status') or {}).get('video_status')
        if str(result.get('id'))!=video_id or status not in ('ready','processing','error'):
            raise MetaError('Statut vidéo Meta indisponible.',502)
        return status
    except (MetaError,HTTPError,OSError,KeyError,TypeError,ValueError) as error:
        raise explain(error) from None


def clean_text(value, limit, label, required=True):
    text = value.strip() if isinstance(value, str) else ''
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
    if required and not text:
        raise MetaError(f'{label} : champ obligatoire.')
    return text[:limit]


def validate(body):
    """Contrôle la demande de campagne et retourne une spécification normalisée."""
    if not isinstance(body, dict):
        raise MetaError('Demande invalide.')
    objective = body.get('objective')
    if not isinstance(objective, str) or objective not in OBJECTIVES:
        raise MetaError('La publication automatique sur Meta est disponible pour l’objectif « Visites du site ».')
    page_id = str(body.get('page_id') or '')
    if not META_ID.fullmatch(page_id):
        raise MetaError('Choisissez la Page Facebook qui publiera l’annonce.')
    try:
        cents = body.get('budget_cents')
        if type(cents) is not int:
            raise ValueError()
    except (TypeError, ValueError):
        raise MetaError('Budget quotidien invalide.') from None
    if not MIN_DAILY_CENTS <= cents <= MAX_DAILY_CENTS:
        raise MetaError('Budget quotidien hors limites.')
    countries = body.get('countries')
    if (not isinstance(countries, list) or not 1 <= len(countries) <= 25
            or not all(isinstance(c, str) and COUNTRY.fullmatch(c) for c in countries)):
        raise MetaError('Choisissez au moins un pays de diffusion.')
    placements = body.get('placements')
    if not isinstance(placements, list) or not placements or any(p not in PLACEMENTS for p in placements):
        raise MetaError('Choisissez Facebook, Instagram ou les deux.')
    instagram_id = str(body.get('instagram_id') or '')
    if 'instagram' in placements and not META_ID.fullmatch(instagram_id):
        raise MetaError('Choisissez un compte Instagram autorisé.')
    if body.get('standard_category_confirmed') is not True:
        raise MetaError('Confirmez que la publicité ne relève pas d’une catégorie spéciale Meta.')
    start = body.get('start_time')
    if start is not None:
        try:
            dt = datetime.fromisoformat(start.replace('Z', '+00:00'))
            if dt.tzinfo is None or not time.time() + 300 <= dt.timestamp() <= time.time() + 365 * 86400:
                raise ValueError()
            start = dt.astimezone(timezone.utc).isoformat()
        except (ValueError, TypeError, AttributeError, OverflowError):
            raise MetaError('Choisissez une date de début future (5 minutes à 365 jours).') from None
    link = clean_text(body.get('link'), 1000, 'Lien de destination')
    try:
        parsed = urlsplit(link)
        valid_link = parsed.scheme == 'https' and bool(parsed.hostname) and not parsed.username and not parsed.password
    except ValueError:
        valid_link = False
    if not valid_link:
        raise MetaError('Le lien de destination doit être une adresse HTTPS.')
    spec = {
        'objective': objective, 'page_id': page_id, 'cents': cents, 'countries': sorted(set(countries)),
        'placements': sorted(set(placements)), 'link': link, 'instagram_id': instagram_id, 'start_time': start,
        'title': clean_text(body.get('title'), 255, 'Titre'),
        'message': clean_text(body.get('message'), 2000, 'Texte de l’annonce'),
        'description': clean_text(body.get('description'), 255, 'Description', required=False),
        'image': decode_image(body.get('image_data')),
        'beneficiary': clean_text(body.get('beneficiary'), 512, 'Bénéficiaire', required=False),
        'payor': clean_text(body.get('payor'), 512, 'Payeur', required=False),
    }
    video_id = body.get('video_id')
    if video_id is not None and (not isinstance(video_id,str) or not META_ID.fullmatch(video_id)):
        raise MetaError('Identifiant vidéo invalide.')
    spec['video_id'] = video_id
    spec['dsa'] = bool(DSA_COUNTRIES.intersection(spec['countries']))
    if spec['dsa'] and not spec['beneficiary']:
        raise MetaError('Ciblage dans l’Union européenne : indiquez le bénéficiaire de la publicité '
                        '(nom de votre entreprise ou de votre marque).')
    spec['payor'] = spec['payor'] or spec['beneficiary']
    spec['name'] = ('Diffuséo · ' + spec['title'])[:120]
    return spec


def create_campaign(shop, body):
    """Crée campagne, ensemble, création et publicité EN PAUSE. Supprime la campagne si une étape échoue."""
    spec = validate(body)
    sandbox = sandbox_config(shop)
    if sandbox and spec['page_id'] != sandbox['page']['id']:
        raise MetaError('Cette Page n’est pas associée au compte de test Meta.', 403)
    token, account, currency = sandbox_connection(sandbox) if sandbox else connection(shop)
    owner = 'sandbox' if sandbox else connection_owner(shop,token,account)
    if not sandbox and not owner:
        raise MetaError('Reconnectez Meta avant de créer une campagne.', 409)
    try:
        if not sandbox:
            require_permissions(token)
            account_details(token, account, currency)
            if spec['page_id'] not in {p['id'] for p in list_pages(token)}:
                raise MetaError('Cette Page n’est pas accessible à votre compte Meta.', 403)
            if 'instagram' in spec['placements'] and spec['instagram_id'] not in {p['id'] for p in instagram_accounts(token, account)}:
                raise MetaError('Ce compte Instagram n’est pas associé au compte publicitaire.', 403)
        elif 'instagram' in spec['placements'] and spec['instagram_id'] != sandbox.get('instagram_id'):
            raise MetaError('Compte Instagram non autorisé dans le bac à sable.', 403)
    except (MetaError, HTTPError, OSError, KeyError, TypeError, ValueError) as error:
        raise explain(error) from None
    if spec['video_id']:
        if sandbox or not video_enabled():
            raise MetaError('La publication vidéo Meta n’est pas encore activée.', 403)
        if video_status(shop, spec['video_id'], (token,account,currency,owner)) != 'ready':
            raise MetaError('Attendez la fin du traitement de la vidéo par Meta.', 409)
    if amount_for(currency, spec['cents']) < 1 or (currency in ZERO_DECIMAL and spec['cents'] % 100):
        raise MetaError('Budget insuffisant dans la devise du compte.')
    objective, goal = OBJECTIVES[spec['objective']]
    campaign_id = None
    try:
        images = call(token, 'POST', f'{account}/adimages',
                      {'bytes': base64.b64encode(spec['image']).decode('ascii')})
        image_hash = next(iter((images.get('images') or {}).values()), {}).get('hash')
        if not image_hash:
            raise MetaError('Meta n’a pas accepté l’image.', 502)
        campaign_id = call(token, 'POST', f'{account}/campaigns', {
            'name': spec['name'], 'objective': objective, 'status': 'PAUSED', 'special_ad_categories': [],
            'buying_type': 'AUCTION', 'daily_budget': amount_for(currency, spec['cents']),
            'bid_strategy': 'LOWEST_COST_WITHOUT_CAP'})['id']
        targeting = {'geo_locations': {'countries': spec['countries']}, 'age_min': 18,
                     'publisher_platforms': spec['placements'],
                     'targeting_automation': {'advantage_audience': 0}}
        adset_fields = {'name': spec['name'] + ' · ensemble', 'campaign_id': campaign_id, 'status': 'PAUSED',
                        'billing_event': 'IMPRESSIONS', 'optimization_goal': goal, 'destination_type': 'WEBSITE',
                        'targeting': targeting}
        if spec['start_time']:
            adset_fields['start_time'] = spec['start_time']
        if spec['dsa']:
            adset_fields.update(dsa_beneficiary=spec['beneficiary'], dsa_payor=spec['payor'])
        adset_id = call(token, 'POST', f'{account}/adsets', adset_fields)['id']
        link_data = {'link': spec['link'], 'message': spec['message'], 'name': spec['title'],
                     'image_hash': image_hash,
                     'call_to_action': {'type': CTA.get(spec['objective'], 'LEARN_MORE'),
                                        'value': {'link': spec['link']}}}
        if spec['description']:
            link_data['description'] = spec['description']
        story = {'page_id': spec['page_id']}
        if spec['video_id']:
            story['video_data'] = {'video_id':spec['video_id'], 'image_hash':image_hash,
                                   'title':spec['title'], 'message':spec['message'],
                                   'call_to_action':link_data['call_to_action']}
            if spec['description']:
                story['video_data']['link_description'] = spec['description']
        else:
            story['link_data'] = link_data
        if 'instagram' in spec['placements']:
            story['instagram_user_id'] = spec['instagram_id']
        creative_id = call(token, 'POST', f'{account}/adcreatives', {
            'name': spec['name'] + ' · création', 'object_story_spec': story})['id']
        ad_id = call(token, 'POST', f'{account}/ads', {
            'name': spec['name'], 'adset_id': adset_id, 'status': 'PAUSED',
            'creative': {'creative_id': creative_id}})['id']
    except Exception as error:  # nettoyage : ne laisse pas de campagne incomplète chez Meta
        if campaign_id:
            try:
                call(token, 'POST', campaign_id, {'status': 'DELETED'})
            except Exception:  # noqa: BLE001 - le nettoyage ne doit pas masquer l'erreur d'origine
                pass
        if isinstance(error, (MetaError, HTTPError, OSError, KeyError, TypeError, ValueError, StopIteration)):
            raise explain(error) from None
        raise
    record = {'provider': 'meta', 'campaign_id': campaign_id, 'adset_id': adset_id, 'ad_id': ad_id,
              'creative_id': creative_id, 'account': account, 'name': spec['name'], 'status': 'PAUSED',
              'currency': currency, 'daily_cents': spec['cents'], 'countries': spec['countries'],
              'placements': spec['placements'], 'link': spec['link'], 'created_at': time.time(),
              'page_id': spec['page_id'], 'instagram_id': spec['instagram_id'], 'start_time': spec['start_time']}
    if spec['video_id']:
        record['video_id'] = spec['video_id']
    if sandbox:
        record['sandbox'] = True
    # En cas de révocation/changement concurrent, ne pas recréer de données locales après effacement.
    if not sandbox and (store.get_connection(shop, 'meta') or {}).get('meta_owner') != owner:
        raise MetaError('Connexion Meta modifiée : vérifiez la campagne en pause dans Meta.', 409)
    if store.save_campaign(shop, record, meta_owner=owner) is False:
        raise MetaError('Connexion Meta modifiée : vérifiez la campagne en pause dans Meta.', 409)
    return record


def sandbox_connection(sandbox):
    token, account = sandbox['token'], sandbox['account']
    try:
        data = call(token, 'GET', account, {'fields': 'id,currency,account_status'})
    except (HTTPError, OSError, KeyError, TypeError, ValueError) as error:
        raise explain(error) from None
    if data.get('id') != account or data.get('account_status') != 1 or not data.get('currency'):
        raise MetaError('Le compte publicitaire de test Meta n’est pas disponible.', 409)
    return token, account, data['currency'].upper()


def campaign_token(shop, record):
    if not record.get('sandbox'):
        token, account, _ = connection(shop)
        if account != record['account']:
            raise MetaError('Sélectionnez le compte publicitaire de cette campagne.', 409)
        return token
    sandbox = sandbox_config(shop)
    if not sandbox or sandbox['account'] != record['account']:
        raise MetaError('Le compte de test Meta de cette campagne est indisponible.', 409)
    return sandbox['token']


def set_status(shop, campaign_id, status, confirmation=None):
    record = store.get_campaign(shop, 'meta', campaign_id)
    if not record:
        raise MetaError('Campagne introuvable pour cette boutique.', 404)
    if record.get('sandbox') and status == 'ACTIVE':
        raise MetaError('Les campagnes du compte de test Meta restent en pause.', 403)
    if status not in ('ACTIVE', 'PAUSED'):
        raise MetaError('Statut invalide.')
    if status == 'ACTIVE':
        if not activation_enabled():
            raise MetaError('Activation directe désactivée jusqu’à la validation Meta et Shopify.', 403)
        if (not isinstance(confirmation, dict) or confirmation.get('confirm_activation') is not True
                or type(confirmation.get('budget_cents')) is not int
                or confirmation['budget_cents'] != record['daily_cents']
                or confirmation.get('currency') != record['currency'] or record['status'] != 'PAUSED'):
            raise MetaError('Confirmez explicitement le budget et la devise de cette campagne.', 409)
    token = campaign_token(shop, record)
    try:
        if status == 'ACTIVE':
            require_permissions(token)
            account_details(token, record['account'], record['currency'])
            remote = call(token, 'GET', record['campaign_id'], {'fields': 'status,daily_budget,account_id'})
            if (remote.get('status') != 'PAUSED' or str(remote.get('daily_budget')) != str(amount_for(record['currency'], record['daily_cents']))
                    or str(remote.get('account_id')) != record['account'].removeprefix('act_')):
                raise MetaError('Le statut, compte ou budget a changé dans Meta. Vérifiez la campagne dans Ads Manager.', 409)
            # l'ensemble et la publicité doivent aussi être actifs pour diffuser
            for object_id in (record['ad_id'], record['adset_id'], record['campaign_id']):
                call(token, 'POST', object_id, {'status': 'ACTIVE'})
        else:
            call(token, 'POST', record['campaign_id'], {'status': 'PAUSED'})
    except (MetaError, HTTPError, OSError, KeyError, TypeError, ValueError) as error:
        # En cas d'échec d'une activation partielle, priorité à la pause de la campagne parent.
        if status == 'ACTIVE' and not isinstance(error, MetaError):
            try:
                call(token, 'POST', record['campaign_id'], {'status': 'PAUSED'})
            except Exception:
                logger.warning('Meta: échec de la remise en pause; vérifier Ads Manager')
        raise explain(error) from None
    store.update_campaign_status(shop, 'meta', campaign_id, status)
    return {**record, 'status': status}


def _number(value, cast=float):
    try:
        number = cast(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def insights(shop, campaign_id, period="last_30d", platform=None):
    """Résultats réels (Meta Insights). Les mesures indisponibles valent None, pas 0."""
    if not isinstance(period, str) or period not in PERIODS or platform not in (None, *PLACEMENTS):
        raise MetaError('Filtre de statistiques invalide.')
    record = store.get_campaign(shop, 'meta', campaign_id)
    if not record:
        raise MetaError('Campagne introuvable pour cette boutique.', 404)
    token = campaign_token(shop, record)
    try:
        state = call(token, 'GET', record['campaign_id'], {'fields': 'effective_status,status'})
        data = [] if record.get('sandbox') else call(token, 'GET', record['campaign_id'] + '/insights',
                    {'fields': FIELDS_INSIGHTS, 'date_preset': period, **({'breakdowns': 'publisher_platform'} if platform else {})}).get('data') or []
        if platform:
            data = [row for row in data if row.get('publisher_platform') == platform]
    except (HTTPError, OSError, KeyError, TypeError, ValueError) as error:
        raise explain(error) from None
    row = data[0] if data else {}
    def purchase(entries):
        # Les métriques d’achat indisponibles restent null; jamais de somme des types dupliqués.
        for kind in ('omni_purchase', 'purchase', 'offsite_conversion.fb_pixel_purchase'):
            for item in entries if isinstance(entries, list) else []:
                if isinstance(item, dict) and item.get('action_type') == kind:
                    return _number(item.get('value'))
        return None
    return {
        'campaign_id': record['campaign_id'], 'name': record['name'], 'status': record['status'],
        'effective_status': state.get('effective_status') or state.get('status'),
        'currency': row.get('account_currency') or record['currency'],
        'period': period, 'platform': platform, 'has_data': bool(data), 'spend': _number(row.get('spend')), 'impressions': _number(row.get('impressions'), int),
        'reach': _number(row.get('reach'), int), 'clicks': _number(row.get('clicks'), int), 'link_clicks': _number(row.get('inline_link_clicks'), int),
        'ctr': _number(row.get('ctr')), 'cpc': _number(row.get('cpc')), 'cpm': _number(row.get('cpm')),
        'purchases': purchase(row.get('actions')), 'roas': purchase(row.get('purchase_roas')), 'fetched_at': time.time(),
        'manager_url': 'https://adsmanager.facebook.com/adsmanager/manage/campaigns?act='
                       + record['account'].removeprefix('act_') + '&selected_campaign_ids=' + record['campaign_id'],
    }


def _read_body(handler, limit=MAX_BODY):
    try:
        size = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        return None
    if not 0 < size <= limit:
        return None
    try:
        return json.loads(handler.rfile.read(size))
    except (ValueError, UnicodeError):
        return None


def route(handler, method):
    path = urlsplit(handler.path).path
    if not path.startswith('/api/campaigns'):
        return False
    if method == 'POST' and not cfg.origin_ok(handler.headers):
        handler.error_json(403, 'Origine non autorisée.')
        return True
    shop, _ = authenticate(handler)
    if not shop:
        handler.error_json(401, 'Session Shopify invalide ou expirée.')
        return True
    from saas_auth import is_tenant
    if is_tenant(shop) and method == 'POST' and path.endswith('/activate'):
        handler.error_json(403, 'Activez la campagne dans le gestionnaire officiel de votre régie.')
        return True
    if cfg.shopify_export_only(shop) or cfg.google_review_shop(shop):
        handler.error_json(404, 'Cette régie est indisponible pour cette boutique.')
        return True
    try:
        if path == '/api/campaigns' and method == 'GET':
            sandbox = sandbox_config(shop)
            payload = {'campaigns': store.list_campaigns(shop), 'meta_ready': bool(sandbox) or connectors.configured('meta'),
                       'activation_enabled': activation_enabled() and not sandbox}
            if sandbox:
                payload['sandbox'] = {'account': sandbox['account']}
        elif path == '/api/campaigns/meta/pages' and method == 'GET':
            try:
                payload = discovery(shop)
            except (MetaError, HTTPError, OSError, KeyError, TypeError, ValueError) as error:
                raise explain(error) from None
        elif path == '/api/campaigns/meta/videos' and method == 'POST':
            body = _read_body(handler, MAX_VIDEO_BODY)
            if not isinstance(body,dict):
                raise MetaError('Demande vidéo invalide ou trop volumineuse.',413)
            payload = upload_video(shop,body.get('video_data'))
        elif re.fullmatch(r'/api/campaigns/meta/videos/\d{1,30}',path) and method == 'GET':
            payload = {'status':video_status(shop,path.rsplit('/',1)[1])}
        elif path == '/api/campaigns/meta' and method == 'POST':
            body = _read_body(handler)
            if body is None:
                raise MetaError('Demande invalide ou trop volumineuse.', 413)
            payload = {'campaign': create_campaign(shop, body)}
        else:
            match = re.fullmatch(r'/api/campaigns/meta/(\d{1,30})/(activate|pause|insights)', path)
            if not match or (match.group(2) == 'insights') != (method == 'GET') or method not in ('GET', 'POST'):
                handler.error_json(404, 'Route inconnue.')
                return True
            campaign_id, action = match.groups()
            if action == 'insights':
                query = parse_qs(urlsplit(handler.path).query)
                payload = insights(shop, campaign_id, query.get('period', ['last_30d'])[0], query.get('platform', [None])[0])
            else:
                payload = {'campaign': set_status(shop, campaign_id, 'ACTIVE' if action == 'activate' else 'PAUSED', _read_body(handler) if action == 'activate' else None)}
    except MetaError as error:
        handler.error_json(error.status, str(error))
        return True
    handler.reply(200, json.dumps(payload, ensure_ascii=False).encode(), 'application/json')
    return True
