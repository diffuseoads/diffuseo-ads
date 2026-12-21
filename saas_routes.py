"""Public SaaS entry point and private account routes. Disabled by default."""
import json
from urllib.parse import urlsplit

import app_config as cfg
import saas_auth as auth
import saas_stripe as stripe
import saas_pilot_legal as pilot_legal


def respond(h, status, data, headers=None):
    h.reply(status,json.dumps(data,ensure_ascii=False).encode(),'application/json',headers)
    return True


def read(h, limit=4096, raw=False):
    size=int(h.headers.get('Content-Length','0'))
    if not 0 < size <= limit:
        raise ValueError('Requête invalide.')
    data=h.rfile.read(size)
    if raw:
        return data
    data=json.loads(data)
    if not isinstance(data,dict):
        raise ValueError('Requête invalide.')
    return data


def redirect(h, target):
    h.reply(303,b'','text/plain',{'Location':target})
    return True


def route(h, method):
    path=urlsplit(h.path).path
    if not (path in ('/saas','/saas/dashboard','/webhooks/stripe-ads') or path in pilot_legal.PAGES or path.startswith('/api/saas/')):
        return False
    if not auth.enabled():
        h.error_json(404,'Espace indépendant non ouvert.')
        return True
    if method == 'GET' and path in pilot_legal.PAGES:
        h.reply(200,pilot_legal.render(path).encode(),'text/html; charset=utf-8',{
          'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
          'Referrer-Policy':'no-referrer'})
        return True
    if path == '/webhooks/stripe-ads' and method == 'POST':
        try:
            stripe.webhook(read(h,1024*1024,raw=True),h.headers.get('Stripe-Signature',''))
            return respond(h,200,{'ok':True})
        except (ValueError,TypeError):
            h.error_json(400,'Événement invalide.')
        except Exception as e:
            # Stripe's signature errors may not inherit ValueError. Never log the body or secret.
            if type(e).__name__ == 'SignatureVerificationError':
                h.error_json(400,'Signature invalide.')
            else:
                h.error_json(503,'Traitement temporairement indisponible.')
        return True
    if method == 'GET' and path == '/saas':
        page=(cfg.ROOT/'saas_login.html').read_text(encoding='utf-8')
        h.reply(200,page.encode(),'text/html; charset=utf-8',{
          'Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
          'Referrer-Policy':'no-referrer'})
        return True
    if method == 'GET' and path == '/saas/dashboard':
        if not auth.authenticated(h):
            return redirect(h,'/saas')
        page=(cfg.ROOT/'index.html').read_text(encoding='utf-8')
        page=page.replace('<body>', '<body data-saas="true" class="locked">',1)
        h.reply(200,page.encode(),'text/html; charset=utf-8',{'Content-Security-Policy':"frame-ancestors 'none'; base-uri 'self'; object-src 'none'"})
        return True
    if path == '/api/saas/status' and method == 'GET':
        return respond(h,200,{'authenticated':bool(auth.authenticated(h)), 'signup':auth.registration_open() or (not stripe.live() and auth.email_ready() and auth.terms_ready() and bool(cfg.env('SAAS_TEST_EMAILS'))),
            'email_ready':auth.email_ready(),'payments_ready':stripe.ready(),'payment_test':not stripe.live(),
            'terms_version':cfg.env('SAAS_TERMS_VERSION'),'terms_url':cfg.env('SAAS_TERMS_URL'),
            'privacy_url':cfg.env('SAAS_PRIVACY_URL')})
    if method != 'POST' or not auth.same_origin(h):
        h.error_json(403,'Origine non autorisée.')
        return True
    try:
        if path == '/api/saas/request-link':
            data=read(h)
            email=data.get('email')
            company=data.get('company')
            if not isinstance(email,str):
                raise ValueError('Adresse e-mail invalide.')
            auth.request_link(email,company,h.client_address[0])
            return respond(h,200,{'message':'Si ce compte peut recevoir un lien, consultez votre boîte e-mail.'})
        if path == '/api/saas/exchange':
            data=read(h)
            token=auth.exchange(data.get('token'), data.get('accepted') is True, data.get('version'))
            return respond(h,200,{'ok':True},{'Set-Cookie':auth.cookie_header(token)})
        if path == '/api/saas/logout':
            auth.logout(h)
            return respond(h,200,{'ok':True},{'Set-Cookie':auth.cookie_header()})
        tenant=auth.authenticated(h)
        if not tenant:
            h.error_json(401,'Connectez-vous à votre compte.')
            return True
        if path == '/api/saas/portal':
            return respond(h,200,{'url':stripe.portal(tenant)})
    except PermissionError as e:
        h.error_json(403,str(e))
        return True
    except (ValueError,TypeError) as e:
        h.error_json(400,str(e))
        return True
    except Exception:
        h.error_json(503,'Service temporairement indisponible.')
        return True
    h.error_json(404,'Route inconnue.')
    return True


def strict_cookie_origin(h):
    """Existing Shopify bearer behavior remains untouched. Block cookie-CSRF writes."""
    if auth.authenticated(h) and not auth.same_origin(h):
        h.error_json(403,'Origine non autorisée.')
        return False
    return True
