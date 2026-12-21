"""Stripe subscription boundary for the independent Ads product only.

Checkout and webhook processing are closed until all three plan pairs, restricted
API key, signing secret and explicit mode are configured.
"""
import json
import re
import secrets
import string
import threading
import time

import app_config as cfg
import saas_auth as auth
import store

_lock = threading.RLock()
PLANS = ('starter', 'pro', 'business')
INTERVALS = ('monthly', 'annual')
RISK = {'charge.dispute.created', 'charge.refunded', 'radar.early_fraud_warning.created'}
EVENTS = RISK | {'checkout.session.completed', 'checkout.session.async_payment_succeeded',
    'checkout.session.async_payment_failed', 'customer.subscription.created',
    'customer.subscription.updated', 'customer.subscription.deleted', 'invoice.paid',
    'invoice.payment_failed'}


def prices():
    return {(p, i): cfg.env(f'SAAS_STRIPE_PRICE_{p.upper()}_{i.upper()}')
            for p in PLANS for i in INTERVALS}


def live():
    return cfg.env('SAAS_STRIPE_MODE') == 'live'


def ready():
    key = cfg.env('SAAS_STRIPE_KEY')
    mode = cfg.env('SAAS_STRIPE_MODE')
    ids = list(prices().values())
    return auth.enabled() and (mode == 'test' or auth.commercial_approved()) and mode in ('test','live') and key.startswith(('rk_'+mode+'_', 'sk_'+mode+'_')) \
        and cfg.env('SAAS_STRIPE_WEBHOOK_SECRET').startswith('whsec_') \
        and re.fullmatch(r'bpc_[A-Za-z0-9]+', cfg.env('SAAS_STRIPE_PORTAL_CONFIGURATION')) \
        and len(set(ids)) == 6 and all(re.fullmatch(r'price_[A-Za-z0-9]+', p) for p in ids)


def client():
    if not ready():
        raise ValueError('Paiements non configurés.')
    from stripe import StripeClient
    return StripeClient(cfg.env('SAAS_STRIPE_KEY'), stripe_version='2026-11-18.endive')


def as_dict(obj):
    return obj if isinstance(obj, dict) else obj.to_dict()


def customer_column():
    return 'stripe_customer' if live() else 'stripe_customer_test'


def _price_valid(obj, p, interval):
    import billing
    obj = as_dict(obj)
    return obj.get('active') and bool(obj.get('livemode')) == live() and obj.get('currency') == 'usd' \
        and obj.get('unit_amount') == 100 * billing.price(p, interval) \
        and (obj.get('recurring') or {}).get('interval') == ('month' if interval == 'monthly' else 'year') \
        and (obj.get('recurring') or {}).get('interval_count') == 1


def get_customer(tenant, c):
    row = auth.row_for(tenant)
    if not row:
        raise PermissionError('Compte inconnu.')
    customer = row[customer_column()]
    if not customer:
        obj = c.v1.customers.create({'email':row['email'], 'name':row['company']},
            options={'idempotency_key':'diffuseo-ads:'+tenant+':'+cfg.env('SAAS_STRIPE_MODE')})
        customer = obj['id']
        with auth.db() as db:
            column = customer_column()
            db.execute(f'UPDATE tenants SET {column}=? WHERE id=? AND {column} IS NULL', (customer,tenant))
    return customer


def subscriptions(c, customer):
    result = as_dict(c.v1.subscriptions.list({'customer':customer,'status':'all','limit':100}))
    if result.get('has_more'):
        raise ValueError('Trop d’abonnements : contactez le support.')
    return result['data']


def checkout(tenant, plan, interval):
    if (plan, interval) not in prices():
        raise ValueError('Forfait inconnu.')
    with _lock:
        c = client()
        if auth.row_for(tenant)['risk_hold']:
            raise PermissionError('Compte en vérification.')
        customer = get_customer(tenant, c)
        if any(s['status'] not in ('canceled','incomplete_expired') for s in subscriptions(c, customer)):
            raise ValueError('Gérez votre abonnement existant dans le portail client.')
        pending = as_dict(c.v1.checkout.sessions.list({'customer':customer,'status':'open','limit':10}))
        if pending['data']:
            # Never create a second open subscription checkout for the same customer.
            raise ValueError('Une tentative de paiement est déjà ouverte. Terminez-la ou attendez son expiration.')
        pid = prices()[plan,interval]
        if not _price_valid(c.v1.prices.retrieve(pid), plan, interval):
            raise ValueError('Tarif Stripe incompatible. Contactez le support.')
        tag = 'diffuseo_ads_' + ''.join(secrets.choice(string.ascii_lowercase) for _ in range(8))
        obj = c.v1.checkout.sessions.create({'customer':customer,'mode':'subscription',
            'integration_identifier':tag, 'line_items':[{'price':pid,'quantity':1}],
            'success_url':auth.base_url()+'/saas/dashboard?billing=retour',
            'cancel_url':auth.base_url()+'/saas/dashboard#billing',
            'expires_at':int(time.time())+1800,'billing_address_collection':'required'})
        return obj['url']


def portal(tenant):
    c = client()
    row = auth.row_for(tenant)
    if not row or not row[customer_column()]:
        raise ValueError('Aucun compte de facturation.')
    obj = c.v1.billing_portal.sessions.create({'customer':row[customer_column()],
        'configuration':cfg.env('SAAS_STRIPE_PORTAL_CONFIGURATION'),
        'return_url':auth.base_url()+'/saas/dashboard#billing'})
    return obj['url']


def sync(tenant):
    """Retrieve authoritative state, never infer access from the browser return URL."""
    row = auth.row_for(tenant)
    now = time.time()
    if not row or not ready() or not row[customer_column()] or row['risk_hold']:
        store.save_billing(tenant,'free',None,'NONE',None,False,None,None,now)
        return
    c = client()
    reverse = {v:k for k,v in prices().items()}
    active = []
    for sub in subscriptions(c,row[customer_column()]):
        if sub.get('status') != 'active' or bool(sub.get('livemode')) != live():
            continue
        items = (sub.get('items') or {}).get('data',[])
        if len(items) != 1 or items[0].get('quantity') != 1:
            continue
        item = items[0]
        price = item.get('price') or {}
        match = reverse.get(price.get('id'))
        end = item.get('current_period_end') or sub.get('current_period_end')
        invoice_id = sub.get('latest_invoice')
        if not match or not end or end <= now or not invoice_id or not _price_valid(price,*match):
            continue
        inv = as_dict(c.v1.invoices.retrieve(invoice_id))
        if inv.get('status') == 'paid' and inv.get('customer') == row[customer_column()]:
            active.append((sub,match,end))
    if len(active) != 1:
        store.save_billing(tenant,'free',None,'NONE',None,not live(),None,None,now)
        return
    sub,(p,i),end = active[0]
    store.save_billing(tenant,p,i,'ACTIVE',sub['id'],not live(),None,end,now)


def current(tenant):
    row = auth.row_for(tenant)
    state = store.get_billing(tenant)
    if not ready() or not row or row['risk_hold'] or not state or state['status'] != 'ACTIVE' \
        or bool(state['test']) == live() or (state['period_end'] or 0) <= time.time() \
        or time.time()-(state['synced_at'] or 0) > 900:
        return None
    return state


def webhook(raw, signature):
    if not ready():
        raise ValueError('Paiements non configurés.')
    import stripe
    event = as_dict(stripe.Webhook.construct_event(raw, signature, cfg.env('SAAS_STRIPE_WEBHOOK_SECRET')))
    if bool(event['livemode']) != live():
        raise ValueError('Mode Stripe incohérent.')
    kind = event['type']
    if kind not in EVENTS:
        return
    obj = event['data']['object']
    with _lock:
        with auth.db() as db:
            if db.execute('SELECT 1 FROM saas_stripe_events WHERE id=?',(event['id'],)).fetchone():
                return
        customer = obj.get('customer')
        if kind in RISK and not customer and obj.get('charge'):
            customer = as_dict(client().v1.charges.retrieve(obj['charge'])).get('customer')
        if not customer:
            return
        with auth.db() as db:
            row = db.execute(f'SELECT id FROM tenants WHERE {customer_column()}=?',(customer,)).fetchone()
            if not row:
                return  # Events belonging to Suite/Automation never affect Ads.
            tenant = row['id']
            if kind in RISK:
                db.execute('UPDATE tenants SET risk_hold=1 WHERE id=?',(tenant,))
        # Authoritative re-read makes out-of-order lifecycle events safe.
        sync(tenant)
        with auth.db() as db:
            db.execute('INSERT OR IGNORE INTO saas_stripe_events VALUES(?,?)',(event['id'],int(time.time())))
