"""Optional Suite information in Ads App Home; no billing or data integration.

Disabled unless Shopify has expressly approved the proposed placement and link.
This gate is global (not based on shop identity, review status, or user agent).
"""
import json

NAV_ANCHOR = '  </nav>\n  <div class="premiumSidebarBottom">'
PANEL_ANCHOR = '</section></main>'
STYLE_ANCHOR = '</style><style id="aiAutoDraftStyle">'
MAP_ANCHOR = "billing:'billing',product:'campaign'"
I18N_ANCHOR = 'const extraTranslations={};'
SUITE_URL = 'https://diffuseoads.com/pages/applications#diffuseo-suite'

NAV = '    <a class="premiumNavLink" data-nav="suiteDiscovery" href="#suiteDiscovery"><span aria-hidden="true">✦</span> Diffuséo Suite</a>\n'
TOOLS = ('Studio', 'UGC', 'Social', 'Profit', 'A/B Test', 'Reports', 'Agency',
         'Audit', 'SEO', 'Feed', 'Spy', 'Trends', 'Recovery', 'Retargeting', 'Automation')
COPY = {
    '15 outils marketing complémentaires': {
        'en': '15 complementary marketing tools', 'it': '15 strumenti di marketing complementari',
        'de': '15 ergänzende Marketing-Tools', 'pt': '15 ferramentas de marketing complementares',
        'ru': '15 дополнительных маркетинговых инструментов', 'zh': '15 款互补营销工具',
        'zht': '15 款互補行銷工具'},
    'Création, analyse et optimisation marketing dans un service web distinct.': {
        'en': 'Marketing creation, analysis and optimization in a separate web service.',
        'it': 'Creazione, analisi e ottimizzazione del marketing in un servizio web separato.',
        'de': 'Marketing-Erstellung, Analyse und Optimierung in einem separaten Webdienst.',
        'pt': 'Criação, análise e otimização de marketing num serviço web separado.',
        'ru': 'Создание, анализ и оптимизация маркетинга в отдельном веб-сервисе.',
        'zh': '在独立的网页服务中进行营销创作、分析和优化。',
        'zht': '在獨立的網頁服務中進行行銷創作、分析和最佳化。'},
    'Compte et abonnement distincts. Aucune donnée ni facturation Ads n’est transférée.': {
        'en': 'Separate account and subscription. No Ads data or billing is transferred.',
        'it': 'Account e abbonamento separati. Nessun dato o fatturazione Ads viene trasferito.',
        'de': 'Separates Konto und Abonnement. Keine Übertragung von Ads-Daten oder Abrechnung.',
        'pt': 'Conta e subscrição separadas. Não são transferidos dados nem faturação Ads.',
        'ru': 'Отдельные аккаунт и подписка. Данные и платежи Ads не передаются.',
        'zh': '独立账户和订阅，不传输 Ads 数据或账单。',
        'zht': '獨立帳戶和訂閱，不傳輸 Ads 資料或帳單。'},
    'Découvrir Diffuséo Suite': {
        'en': 'Discover Diffuséo Suite', 'it': 'Scopri Diffuséo Suite',
        'de': 'Diffuséo Suite entdecken', 'pt': 'Descobrir Diffuséo Suite',
        'ru': 'Узнать о Diffuséo Suite', 'zh': '了解 Diffuséo Suite', 'zht': '了解 Diffuséo Suite'},
}
PANEL = ('''<section id="suiteDiscovery" aria-labelledby="suiteDiscoveryTitle">
  <div class="suiteDiscoveryHero">
    <h2 id="suiteDiscoveryTitle">Diffuséo Suite</h2>
    <p class="suiteDiscoveryLead">15 outils marketing complémentaires</p>
    <p>Création, analyse et optimisation marketing dans un service web distinct.</p>
    <ul class="suiteDiscoveryGrid">''' +
    ''.join('<li>' + tool + '</li>' for tool in TOOLS) +
    '''</ul>
    <p class="suiteDiscoveryNote">Compte et abonnement distincts. Aucune donnée ni facturation Ads n’est transférée.</p>
    <a class="suiteDiscoveryAction" href="''' + SUITE_URL +
    '''" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">Découvrir Diffuséo Suite <span aria-hidden="true">↗</span></a>
  </div>
</section>''')
STYLE = '''
/* Scoped Suite discovery; existing Ads components remain unchanged. */
#suiteDiscovery .suiteDiscoveryHero{padding:clamp(18px,3vw,30px);border-radius:16px;background:linear-gradient(125deg,#211843,#3c296b);color:#fff}
#suiteDiscovery #suiteDiscoveryTitle{font-size:clamp(24px,3vw,32px);color:#fff;margin:0 0 8px;letter-spacing:-.03em}
#suiteDiscovery .suiteDiscoveryLead{font-weight:750;color:#e8dcff}
#suiteDiscovery .suiteDiscoveryHero p{line-height:1.55;margin:9px 0}
#suiteDiscovery .suiteDiscoveryGrid{list-style:none;padding:0;margin:20px 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(112px,1fr));gap:9px}
#suiteDiscovery .suiteDiscoveryGrid li{padding:11px 12px;border:1px solid #ffffff37;border-radius:10px;background:#ffffff14;font-weight:650;font-size:13px;overflow-wrap:anywhere}
#suiteDiscovery .suiteDiscoveryNote{font-size:12px;color:#e6dff5}
#suiteDiscovery .suiteDiscoveryAction{display:inline-flex;align-items:center;gap:12px;margin-top:8px;padding:12px 16px;border-radius:10px;background:#fff;color:#2d2357;font-size:13px;font-weight:800;text-decoration:none}
#suiteDiscovery .suiteDiscoveryAction:hover{text-decoration:underline}
#suiteDiscovery .suiteDiscoveryAction:focus-visible{outline:3px solid #d6bdff;outline-offset:3px}
body.locked .premiumNavLink[data-nav="suiteDiscovery"]{display:none!important}
'''


def render(page, *, approved=False):
    """Render a read-only panel only after explicit global compliance approval.

    Fail closed if the source layout has changed: leave the original page intact.
    No API calls, account data, pricing, checkout, or subscription action are added.
    """
    if approved is not True:
        return page
    anchors = (NAV_ANCHOR, PANEL_ANCHOR, STYLE_ANCHOR, MAP_ANCHOR, I18N_ANCHOR)
    if any(page.count(anchor) != 1 for anchor in anchors):
        return page
    return (page.replace(NAV_ANCHOR, NAV + NAV_ANCHOR, 1)
            .replace(PANEL_ANCHOR, '</section>' + PANEL + '</main>', 1)
            .replace(STYLE_ANCHOR, STYLE + STYLE_ANCHOR, 1)
            .replace(MAP_ANCHOR, "billing:'billing',suiteDiscovery:'suiteDiscovery',product:'campaign'", 1)
            .replace(I18N_ANCHOR, 'Object.assign(translations,' + json.dumps(COPY, ensure_ascii=False) +
                     ');\n' + I18N_ANCHOR, 1))
