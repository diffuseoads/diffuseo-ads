// Pixel Diffuséo Ads. Aucune donnée personnelle n'est envoyée : ni nom, ni e-mail, ni téléphone,
// ni adresse. Le serveur déduit le pays et la ville de la connexion sans conserver l'adresse IP.
import {register} from '@shopify/web-pixels-extension';

register(({analytics, settings, init}) => {
  const endpoint = settings.endpoint;
  const key = settings.key;
  const shop = init?.data?.shop?.myshopifyDomain;
  if (!endpoint || !key || !shop) return;

  const queue = [];
  let timer = null;

  const flush = () => {
    if (timer) { clearTimeout(timer); timer = null; }
    while (queue.length) {
      const events = queue.splice(0, 40);
      fetch(endpoint, {
        method: 'POST',
        // text/plain : requête simple, sans prévol CORS ni cookie
        headers: {'Content-Type': 'text/plain;charset=UTF-8'},
        body: JSON.stringify({shop, key, events}),
        keepalive: true,
        credentials: 'omit',
      }).catch(() => {});
    }
  };

  const device = (event) => {
    const agent = event?.context?.navigator?.userAgent || '';
    if (/iPad|Tablet|Nexus 7|Nexus 10|SM-T|Kindle|Silk/i.test(agent)) return 'tablette';
    if (/Mobi|Android|iPhone|iPod|Windows Phone/i.test(agent)) return 'mobile';
    return agent ? 'ordinateur' : undefined;
  };

  const send = (name, event, extra = {}, now = false) => {
    const doc = event?.context?.document || {};
    const location = doc.location || {};
    queue.push({
      n: name,
      ts: event?.timestamp,
      c: event?.clientId,
      u: location.href,
      h: location.hostname,
      r: name === 'page' ? doc.referrer : undefined,
      t: doc.title,
      d: device(event),
      ...extra,
    });
    if (now || queue.length >= 20) flush();
    else if (!timer) timer = setTimeout(flush, 3000);
  };

  const money = (value) => (value && typeof value.amount === 'number' ? value.amount : undefined);
  const variantInfo = (variant) => ({
    id: variant?.product?.id || variant?.id,
    name: variant?.product?.title || variant?.title,
  });

  analytics.subscribe('page_viewed', (event) => send('page', event, {}, true));

  analytics.subscribe('collection_viewed', (event) => {
    const collection = event.data?.collection || {};
    send('collection', event, {id: collection.id, name: collection.title});
  });

  analytics.subscribe('product_viewed', (event) => {
    const variant = event.data?.productVariant;
    send('product', event, {...variantInfo(variant), a: money(variant?.price), cur: variant?.price?.currencyCode});
  });

  analytics.subscribe('search_submitted', (event) => {
    send('search', event, {name: event.data?.searchResult?.query});
  });

  analytics.subscribe('cart_viewed', (event) => send('cart_view', event));

  analytics.subscribe('product_added_to_cart', (event) => {
    const line = event.data?.cartLine;
    send('cart_add', event, {
      ...variantInfo(line?.merchandise),
      q: line?.quantity,
      a: money(line?.cost?.totalAmount),
      cur: line?.cost?.totalAmount?.currencyCode,
    }, true);
  });

  analytics.subscribe('product_removed_from_cart', (event) => {
    const line = event.data?.cartLine;
    send('cart_remove', event, {...variantInfo(line?.merchandise), q: line?.quantity}, true);
  });

  analytics.subscribe('checkout_started', (event) => {
    const checkout = event.data?.checkout;
    send('checkout', event, {a: money(checkout?.totalPrice), cur: checkout?.currencyCode}, true);
  });

  analytics.subscribe('checkout_completed', (event) => {
    const checkout = event.data?.checkout || {};
    send('purchase', event, {
      order: checkout.order?.id || checkout.token,
      a: money(checkout.totalPrice),
      cur: checkout.currencyCode,
      items: (checkout.lineItems || []).slice(0, 50).map((item) => ({
        id: item.variant?.product?.id,
        name: item.variant?.product?.title || item.title,
        q: item.quantity,
        a: money(item.finalLinePrice) ?? (money(item.variant?.price) || 0) * (item.quantity || 1),
      })),
    }, true);
  });

  // Inscriptions : formulaires Shopify d'inscription à la newsletter et de création de compte.
  analytics.subscribe('form_submitted', (event) => {
    const fields = event.data?.element?.elements || [];
    const value = (name) => fields.find((field) => field.name === name)?.value;
    const formType = value('form_type');
    if (formType === 'customer' && fields.some((field) => /email/i.test(field.name || ''))) {
      send('subscribe', event, {s: 'newsletter'}, true);
    } else if (formType === 'create_customer'
      && fields.some((field) => field.name === 'customer[accepts_marketing]' && field.value && field.value !== 'false')) {
      send('subscribe', event, {s: 'compte'}, true);
    }
  });

  // Événements publiés par l'extension de thème Diffuséo Ads.
  analytics.subscribe('diffuseo:like', (event) => {
    const data = event.customData || {};
    send(data.liked === false ? 'unlike' : 'like', event, {id: data.productId, name: data.productTitle}, true);
  });

  analytics.subscribe('diffuseo:subscribe', (event) => {
    send('subscribe', event, {s: event.customData?.kind || 'autre'}, true);
  });

  analytics.subscribe('diffuseo:engagement', (event) => {
    const seconds = Number(event.customData?.seconds) || 0;
    if (seconds > 0) send('engagement', event, {sec: Math.min(seconds, 120)});
  });
});
