"""Pages publiques demandées par la fiche Shopify App Store : politique de confidentialité et support.

URL à saisir dans le Partner Dashboard :
  - Politique de confidentialité : APP_URL/privacy   (alias /confidentialite)
  - Support                       : APP_URL/support

Variables : APP_PUBLISHER (nom de l'éditeur), SUPPORT_EMAIL (adresse de contact).
Le texte décrit le fonctionnement réel du code (aucune donnée nominative, pas d'adresse IP stockée).
Faites-le relire avant publication : il ne remplace pas un avis juridique.
"""
import html
import re
from urllib.parse import parse_qs, urlsplit

import app_config as cfg

PUBLISHER = cfg.env('APP_PUBLISHER') or 'L’éditeur de Diffuséo Ads'
SITE = cfg.env('APP_SITE') or 'https://app.diffuseoads.com'
ADDRESS = cfg.env('APP_ADDRESS') or '74 boulevard de Graville, 76600 Le Havre, France'
SUPPORT_EMAIL = cfg.env('SUPPORT_EMAIL')
UPDATED = '17/12/2026'


def _retention():
    try:
        import analytics
        return analytics.RETENTION_DAYS
    except Exception:  # pragma: no cover
        return 90


TEXT = {
    'fr': {
        'privacy_title': 'Politique de confidentialité',
        'support_title': 'Support',
        'updated': 'Mise à jour : {date}',
        'privacy': [
            ('Responsable', '{publisher} édite l’application Diffuséo Ads pour les boutiques Shopify. '
                            'Le marchand qui installe l’application reste responsable du traitement des données de ses visiteurs ; '
                            '{publisher} agit comme sous-traitant.'),
            ('Données du marchand', 'Nom de domaine de la boutique, jeton d’accès Shopify, forfait choisi. '
                                     'Les accès aux régies publicitaires (Meta, Google, TikTok, Microsoft, Pinterest) '
                                     'sont chiffrés sur le serveur et servent uniquement aux fonctions demandées par le marchand.'),
            ('Campagnes Meta', 'Quand le marchand publie une campagne Facebook ou Instagram, Diffuséo Ads envoie à Meta '
                               'le texte, l’image, le lien, le budget, les pays ciblés et le bénéficiaire indiqués, puis '
                               'conserve les identifiants de la campagne pour l’activer, la mettre en pause et afficher ses '
                               'résultats agrégés (dépenses, impressions, clics). Aucune donnée de visiteur n’est envoyée à Meta.'),
            ('Données des visiteurs', 'Avec l’accord du visiteur (bannière de consentement Shopify, catégorie mesure d’audience), '
                                       'le pixel enregistre des données pseudonymisées : pages, collections et produits consultés, '
                                       'panier, achat, source de visite, pays et ville estimés. Aucun nom, e-mail, téléphone, '
                                       'adresse postale ni adresse IP n’est conservé. L’adresse IP sert seulement à estimer la '
                                       'ville au moment de la visite puis n’est pas stockée.'),
            ('Durée de conservation', 'Les visites sont supprimées après {retention} jours. À la désinstallation, les accès, visites et campagnes sont supprimés. Les dates de début des accès gratuits restent enregistrées pour limiter l’accès gratuit à une seule période par boutique, jusqu’à réception de la demande de suppression de boutique de Shopify.'),
            ('Partage', 'Aucune vente ni location de données. La facturation est assurée par Shopify. '
                        'L’hébergeur du serveur traite les données pour le compte de {publisher}.'),
            ('Vos droits', 'Les demandes d’accès et d’effacement transmises par Shopify sont traitées automatiquement. '
                           'Vous pouvez aussi écrire à {contact}.'),
        ],
        'support': [
            ('Contact', 'Écrivez à {contact}. Réponse sous 2 jours ouvrés, sous 24 heures avec le forfait Business.'),
            ('Forfait', 'Changez ou résiliez votre forfait à tout moment depuis la section Forfait de l’application. '
                        'Les frais sont facturés par Shopify.'),
            ('Suivi des visiteurs', 'Le pixel s’installe à l’ouverture de l’application. Activez ensuite l’intégration '
                                    'Diffuséo Ads dans l’éditeur de thème (Applications intégrées).'),
        ],
        'no_contact': 'l’adresse de support indiquée dans la fiche de l’application',
    },
    'en': {
        'privacy_title': 'Privacy policy',
        'support_title': 'Support',
        'updated': 'Last updated: {date}',
        'privacy': [
            ('Controller', '{publisher} publishes the Diffuséo Ads app for Shopify stores. The merchant who installs the app '
                           'remains the controller of their visitors’ data; {publisher} acts as a processor.'),
            ('Merchant data', 'Store domain, Shopify access token, selected plan. Access to ad '
                              'platforms (Meta, Google, TikTok, Microsoft, Pinterest) is encrypted on the server and used only '
                              'for the features the merchant requests.'),
            ('Meta campaigns', 'When the merchant publishes a Facebook or Instagram campaign, Diffuséo Ads sends Meta the '
                               'text, image, link, budget, target countries and beneficiary entered, then stores the campaign '
                               'IDs to activate it, pause it and show its aggregated results (spend, impressions, clicks). '
                               'No visitor data is sent to Meta.'),
            ('Visitor data', 'With the visitor’s consent (Shopify consent banner, analytics category), the pixel records '
                             'pseudonymized data: pages, collections and products viewed, cart, purchase, traffic source, estimated '
                             'country and city. No name, email, phone number, postal address or IP address is stored. The IP '
                             'address is only used to estimate the city at the time of the visit and is not stored.'),
            ('Retention', 'Visits are deleted after {retention} days. Uninstalling deletes connections, visits and campaigns. Free access start dates are retained to limit free access to one period per store until Shopify sends its shop deletion request.'),
            ('Sharing', 'Data is never sold or rented. Billing is handled by Shopify. The server host processes data on '
                        'behalf of {publisher}.'),
            ('Your rights', 'Access and erasure requests sent by Shopify are processed automatically. You can also write to '
                            '{contact}.'),
        ],
        'support': [
            ('Contact', 'Write to {contact}. Reply within 2 business days, within 24 hours on the Business plan.'),
            ('Plan', 'Change or cancel your plan at any time from the Plan section of the app. Charges are billed by Shopify.'),
            ('Visitor tracking', 'The pixel is installed when you open the app. Then enable the Diffuséo Ads embed in the '
                                 'theme editor (App embeds).'),
        ],
        'no_contact': 'the support address shown on the app listing',
    },
    'zh': {
        'privacy_title': '隐私政策',
        'support_title': '支持',
        'updated': '最后更新：{date}',
        'privacy': [
            ('责任主体', '{publisher} 为 Shopify 店铺发布应用 Diffuséo Ads。安装该应用的商家仍是其访客数据的控制者；{publisher} 仅作为数据处理者。'),
            ('商家数据', '店铺域名、Shopify 访问令牌、所选套餐。与广告平台（Meta、Google、TikTok、Microsoft、Pinterest）的连接凭据在服务器上加密存储，仅用于商家请求的功能。'),
            ('Meta 广告活动', '当商家发布 Facebook 或 Instagram 广告活动时，Diffuséo Ads 会向 Meta 发送所填写的文案、图片、链接、预算、目标国家/地区和受益方，并保存广告活动标识符，以便启用、暂停并显示其汇总结果（花费、展示、点击）。不会向 Meta 发送任何访客数据。'),
            ('访客数据', '在访客同意的前提下（Shopify 同意横幅，受众衡量类别），像素会记录假名化数据：浏览的页面、商品系列和商品、购物车、购买、访问来源以及估算的国家/地区和城市。不会保存姓名、电子邮件、电话、邮寄地址或 IP 地址。IP 地址仅用于在访问时估算城市，不会被存储。'),
            ('保存期限', '访问数据在 {retention} 天后删除。卸载时删除连接、访问和广告活动。为防止重复试用，免费使用开始日期保留至收到 Shopify 的店铺删除请求。'),
            ('数据共享', '绝不出售或出租数据。计费由 Shopify 负责。服务器托管方代表 {publisher} 处理数据。'),
            ('您的权利', 'Shopify 转发的访问和删除请求会被自动处理。您也可以写信至 {contact}。'),
        ],
        'support': [
            ('联系方式', '请写信至 {contact}。2 个工作日内回复，Business 套餐 24 小时内回复。'),
            ('套餐', '您可随时在应用的“套餐”部分更改或取消套餐。费用由 Shopify 收取。'),
            ('访客跟踪', '像素会在您打开应用时安装。然后请在主题编辑器（应用嵌入）中启用 Diffuséo Ads 嵌入。'),
        ],
        'no_contact': '应用页面中显示的支持邮箱',
    },
}


TEXT['zht'] = {'privacy_title': '隱私權政策',
 'support_title': '支援',
 'updated': '最後更新：{date}',
 'privacy': [('責任主體', '{publisher} 為 Shopify 商店發佈應用程式 Diffuséo Ads。安裝該應用程式的商家仍是其訪客資料的控制者；{publisher} 僅作為資料處理者。'),
             ('商家資料',
              '商店網域名稱、Shopify '
              '存取權杖、所選方案。與廣告平台（Meta、Google、TikTok、Microsoft、Pinterest）的連線憑證在伺服器上加密儲存，僅用於商家請求的功能。'),
             ('Meta 廣告活動',
              '當商家發佈 Facebook 或 Instagram 廣告活動時，Diffuséo Ads 會向 Meta '
              '傳送所填寫的文案、圖片、連結、預算、目標國家/地區和受益方，並儲存廣告活動識別碼，以便啟用、暫停並顯示其彙總結果（花費、曝光、點擊）。不會向 Meta 傳送任何訪客資料。'),
             ('訪客資料',
              '在訪客同意的前提下（Shopify 同意橫幅，受眾衡量類別），像素會記錄假名化資料：瀏覽的頁面、商品系列和商品、購物車、購買、造訪來源以及估算的國家/地區和城市。不會儲存姓名、電子郵件、電話、郵寄地址或 IP '
              '位址。IP 位址僅用於在造訪時估算城市，不會被儲存。'),
             ('儲存期限',
              '造訪資料在 {retention} 天后刪除。解除安裝時刪除連線、造訪和廣告活動。為避免重複試用，免費使用開始日期保留至收到 Shopify 的商店刪除請求。'),
             ('資料共享', '絕不出售或出租資料。計費由 Shopify 負責。伺服器託管方代表 {publisher} 處理資料。'),
             ('您的權利', 'Shopify 轉發的存取和刪除請求會被自動處理。您也可以寫信至 {contact}。')],
 'support': [('聯絡方式', '請寫信至 {contact}。2 個工作日內回覆，Business 方案 24 小時內回覆。'),
             ('方案', '您可隨時在應用程式的「方案」區段更改或取消方案。費用由 Shopify 收取。'),
             ('訪客追蹤', '像素會在您開啟應用程式時安裝。然後請在佈景主題編輯器（應用程式嵌入）中啟用 Diffuséo Ads 嵌入。')],
 'no_contact': '應用程式頁面中顯示的支援電子郵件地址'}

_AI_PRIVACY = {
    'fr': ('Assistant IA', 'Quand le marchand utilise l’assistant IA, le nom, la description et le lien du produit, ainsi que des indicateurs agrégés de la boutique (pays, appareils, provenances, conversions), peuvent être transmis à un fournisseur de modèles de langage pour proposer un ciblage, des annonces et une répartition de budget. Aucune donnée personnelle de visiteur n’est transmise. L’IA propose, le marchand valide : aucune campagne n’est lancée sans son action.'),
    'en': ('AI assistant', 'When the merchant uses the AI assistant, the product name, description and link, plus aggregated store indicators (countries, devices, sources, conversions), may be sent to a language-model provider to suggest targeting, ads and a budget split. No personal visitor data is sent. The AI suggests and the merchant approves: no campaign is launched without the merchant’s action.'),
    'zh': ('AI 助手', '商家使用 AI 助手时，商品名称、描述和链接，以及商店的汇总指标（国家、设备、来源、转化），可能会发送给语言模型服务商，用于建议受众定位、广告文案和预算分配。不会发送任何访客个人数据。AI 只提供建议，由商家确认：未经商家操作，不会启动任何广告活动。'),
    'zht': ('AI 助理', '商家使用 AI 助理時，商品名稱、描述和連結，以及商店的彙總指標（國家、裝置、來源、轉換），可能會傳送給語言模型服務供應商，用於建議受眾定位、廣告文案和預算分配。不會傳送任何訪客個人資料。AI 僅提供建議，由商家確認：未經商家操作，不會啟動任何廣告活動。'),
}
for _code, _item in _AI_PRIVACY.items():
    TEXT[_code]['privacy'].append(_item)



_GOOGLE_PRIVACY = {
    'fr': ('Données Google Ads', 'Quand le marchand connecte Google Ads, Diffuséo Ads demande l’autorisation https://www.googleapis.com/auth/adwords pour lister ses comptes Google Ads, créer et modifier ses campagnes après son accord, et afficher leurs résultats agrégés (dépenses, impressions, clics, conversions). Les jetons d’accès sont chiffrés sur le serveur, ne sont jamais exposés au navigateur, et sont supprimés à la déconnexion ou à la désinstallation. L’utilisation et le transfert vers toute autre application des informations reçues des API Google respecteront la politique de données utilisateur des services API de Google, y compris les exigences d’utilisation limitée (Limited Use). Ces données servent uniquement à fournir les fonctions demandées par le marchand : elles ne sont ni vendues, ni utilisées pour de la publicité ciblée, ni transmises à des courtiers en données, et aucun humain ne les lit, sauf avec l’accord du marchand, pour la sécurité ou pour respecter la loi. Le marchand peut retirer l’accès à tout moment depuis son compte Google.'),
    'en': ('Google Ads data', 'When the merchant connects Google Ads, Diffuséo Ads requests the https://www.googleapis.com/auth/adwords permission to list their Google Ads accounts, create and edit their campaigns after their approval, and show aggregated results (spend, impressions, clicks, conversions). Access tokens are encrypted on the server, never exposed to the browser, and deleted on disconnection or uninstall. Diffuséo Ads’ use and transfer to any other app of information received from Google APIs will adhere to the Google API Services User Data Policy, including the Limited Use requirements. This data is used only to provide the features the merchant requests: it is not sold, not used for targeted advertising, not shared with data brokers, and no human reads it unless the merchant agrees, for security, or to comply with the law. The merchant can revoke access at any time from their Google account.'),
    'zh': ('Google Ads 数据', '商家连接 Google Ads 时，Diffuséo Ads 会请求 https://www.googleapis.com/auth/adwords 权限，用于列出其 Google Ads 账户、在商家同意后创建和编辑广告活动，并显示汇总结果（花费、展示、点击、转化）。访问令牌在服务器上加密，绝不会暴露给浏览器，并在断开连接或卸载时删除。Diffuséo Ads 对从 Google API 获得的信息的使用及向其他应用的转移，将遵守 Google API 服务用户数据政策，包括有限使用要求。这些数据仅用于提供商家请求的功能：不会出售，不用于定向广告，不提供给数据经纪商，除非商家同意、出于安全或遵守法律，否则无人会阅读。商家可随时在其 Google 账户中撤销访问权限。'),
    'zht': ('Google Ads 資料', '商家連結 Google Ads 時，Diffuséo Ads 會請求 https://www.googleapis.com/auth/adwords 權限，用於列出其 Google Ads 帳戶、在商家同意後建立和編輯廣告活動，並顯示彙總結果（花費、曝光、點擊、轉換）。存取權杖在伺服器上加密，絕不會暴露給瀏覽器，並在中斷連結或解除安裝時刪除。Diffuséo Ads 對從 Google API 取得之資訊的使用及轉移至其他應用程式，將遵守 Google API 服務使用者資料政策，包括有限使用要求。這些資料僅用於提供商家要求的功能：不會出售，不用於定向廣告，不提供給資料經紀商，除非商家同意、基於安全或遵守法律，否則無人會閱讀。商家可隨時在其 Google 帳戶中撤銷存取權。'),
}
for _code, _item in _GOOGLE_PRIVACY.items():
    TEXT[_code]['privacy'].append(_item)



for _code, (_title, _sections) in {'fr': ('À propos', [('Qui sommes-nous', '{publisher} édite Diffuséo Ads, une application Shopify qui prépare des campagnes publicitaires à partir des produits de la boutique et les publie sur Facebook, Instagram, Google, TikTok, Microsoft Ads et Pinterest.'), ('Ce que fait l’application', 'Diffuséo Ads génère des annonces et des vidéos, aide à choisir les pays cibles, suit l’audience de la boutique et connecte les comptes publicitaires du marchand avec son autorisation. Le budget publicitaire est payé directement à chaque régie ; l’abonnement est facturé par Shopify.'), ('Pinterest', 'Avec l’accord du marchand, l’application lit ses comptes publicitaires Pinterest (lecture seule) afin de choisir le compte et d’afficher les campagnes. Aucun mot de passe n’est demandé : l’autorisation passe par la fenêtre officielle de Pinterest.'), ('Entreprise', '{publisher}, {address}. Site : {site}.'), ('Contact', '{contact}'), ('Documents', '{docs}')]), 'en': ('About', [('Who we are', '{publisher} publishes Diffuséo Ads, a Shopify app that prepares advertising campaigns from a store’s products and publishes them on Facebook, Instagram, Google, TikTok, Microsoft Ads and Pinterest.'), ('What the app does', 'Diffuséo Ads generates ads and videos, helps choose target countries, tracks store audience and connects the merchant’s ad accounts with their authorization. Ad spend is paid directly to each ad platform; the subscription is billed by Shopify.'), ('Pinterest', 'With the merchant’s consent, the app reads their Pinterest ad accounts (read-only) to choose the account and display campaigns. No password is requested: authorization goes through Pinterest’s official window.'), ('Company', '{publisher}, {address}. Website: {site}.'), ('Contact', '{contact}'), ('Documents', '{docs}')]), 'zh': ('关于我们', [('我们是谁', '{publisher} 发布 Diffuséo Ads。这是一款 Shopify 应用，可根据店铺商品准备广告活动，并发布到 Facebook、Instagram、Google、TikTok、Microsoft Ads 和 Pinterest。'), ('应用功能', 'Diffuséo Ads 生成广告和视频，协助选择目标国家/地区，跟踪店铺受众，并在商家授权后连接其广告账户。广告预算直接支付给各广告平台，订阅费用由 Shopify 收取。'), ('Pinterest', '经商家同意，应用以只读方式读取其 Pinterest 广告账户，用于选择账户和显示广告活动。不会索取密码，授权通过 Pinterest 官方窗口完成。'), ('公司', '{publisher}，{address}。网站：{site}。'), ('联系方式', '{contact}'), ('文件', '{docs}')]), 'zht': ('關於我們', [('我們是誰', '{publisher} 發佈 Diffuséo Ads。這是一款 Shopify 應用程式，可依據商店商品準備廣告活動，並發佈到 Facebook、Instagram、Google、TikTok、Microsoft Ads 和 Pinterest。'), ('應用程式功能', 'Diffuséo Ads 產生廣告和影片，協助選擇目標國家/地區，追蹤商店受眾，並在商家授權後連結其廣告帳戶。廣告預算直接支付給各廣告平台，訂閱費用由 Shopify 收取。'), ('Pinterest', '經商家同意，應用程式以唯讀方式讀取其 Pinterest 廣告帳戶，用於選擇帳戶和顯示廣告活動。不會索取密碼，授權透過 Pinterest 官方視窗完成。'), ('公司', '{publisher}，{address}。網站：{site}。'), ('聯絡方式', '{contact}'), ('文件', '{docs}')])}.items():
    TEXT[_code]['about_title'] = _title
    TEXT[_code]['about'] = _sections


_EXPORT_ABOUT = {
    'fr': ('Ce que fait l’application', 'Diffuséo Ads prépare des annonces Google Search et TikTok Ads à partir d’un produit Shopify ou d’un lien de destination. Vous pouvez ajuster les annonces et exporter les textes et le ciblage au format JSON pour les reprendre dans le gestionnaire de chaque régie.'),
    'en': ('What the app does', 'Diffuséo Ads prepares Google Search and TikTok Ads drafts from a Shopify product or a destination URL. Edit the ads and export their copy and targeting as JSON for manual use in each platform’s ad manager.'),
    'zh': ('应用功能', 'Diffuséo Ads 可根据 Shopify 商品或目标链接准备 Google 搜索广告和 TikTok 广告草稿。您可以编辑文案和定位，并将其导出为 JSON，以便在各广告平台的管理工具中手动使用。'),
    'zht': ('應用程式功能', 'Diffuséo Ads 可根據 Shopify 商品或目標連結準備 Google 搜尋廣告和 TikTok 廣告草稿。您可以編輯文案和指定目標，並將其匯出為 JSON，以便在各廣告平台的管理工具中手動使用。'),
}


import billing as _billing

_PRICING = {
    'fr': ('Forfaits', 'L’accès de base est gratuit pendant {free_days} jours, sans abonnement automatique. Les forfaits payants sont facturés par Shopify après souscription. Le budget publicitaire est payé directement à chaque régie. Annuel : −{discount} %.', '{price} $ par mois', ' · ',
           {}),
    'en': ('Plans', 'Basic access is free for {free_days} days, with no automatic subscription. Shopify bills paid plans after you subscribe. Ad spend is paid directly to each ad platform. Annual billing: −{discount}%.', '${price} per month', ' · ',
           {'Audience sur 30 jours': '30-day audience', 'Audience sur 90 jours': '90-day audience', 'Alertes de baisse des visiteurs': 'Visitor drop alerts',
            '2 régies publicitaires': '2 ad platforms', '5 régies publicitaires': '5 ad platforms', 'Vidéos avec voix off': 'Videos with voice-over',
            'Tout le forfait Pro': 'Everything in Pro', 'Export CSV des visites': 'CSV export of visits', 'Support prioritaire sous 24 h': 'Priority support within 24 h', 'Assistant IA : 30 requêtes par mois': 'AI assistant: 30 requests per month', 'Assistant IA : 300 requêtes par mois': 'AI assistant: 300 requests per month', 'Assistant IA : 1 500 requêtes par mois': 'AI assistant: 1,500 requests per month'}),
    'zh': ('套餐', '基础功能免费使用 {free_days} 天，不会自动订阅。付费套餐在订阅后由 Shopify 收费。广告预算直接支付给各广告平台。按年付费：-{discount}%。', '每月 {price} 美元', '；',
           {'Audience sur 30 jours': '30 天受众数据', 'Audience sur 90 jours': '90 天受众数据', 'Alertes de baisse des visiteurs': '访客下降提醒',
            '2 régies publicitaires': '2 个广告平台', '5 régies publicitaires': '5 个广告平台', 'Vidéos avec voix off': '带配音的视频',
            'Tout le forfait Pro': '包含 Pro 全部功能', 'Export CSV des visites': '导出访问数据 CSV', 'Support prioritaire sous 24 h': '24 小时内优先支持', 'Assistant IA : 30 requêtes par mois': 'AI 助手：每月 30 次请求', 'Assistant IA : 300 requêtes par mois': 'AI 助手：每月 300 次请求', 'Assistant IA : 1 500 requêtes par mois': 'AI 助手：每月 1,500 次请求'}),
    'zht': ('方案', '基本功能免費使用 {free_days} 天，不會自動訂閱。付費方案於訂閱後由 Shopify 收費。廣告預算直接支付給各廣告平台。按年付費：-{discount}%。', '每月 {price} 美元', '；',
            {'Audience sur 30 jours': '30 天受眾資料', 'Audience sur 90 jours': '90 天受眾資料', 'Alertes de baisse des visiteurs': '訪客下降提醒',
             '2 régies publicitaires': '2 個廣告平台', '5 régies publicitaires': '5 個廣告平台', 'Vidéos avec voix off': '附配音的影片',
             'Tout le forfait Pro': '包含 Pro 全部功能', 'Export CSV des visites': '匯出造訪資料 CSV', 'Support prioritaire sous 24 h': '24 小時內優先支援', 'Assistant IA : 30 requêtes par mois': 'AI 助理：每月 30 次請求', 'Assistant IA : 300 requêtes par mois': 'AI 助理：每月 300 次請求', 'Assistant IA : 1 500 requêtes par mois': 'AI 助理：每月 1,500 次請求'}),
}
for _code, _plan in _PRICING.items():
    TEXT[_code]['pricing_title'] = _plan[0]


def pricing_sections(lang, export_only):
    _, intro, price_format, separator, translations = _PRICING[lang]
    heading = {'fr': 'Facturation', 'en': 'Billing', 'zh': '计费', 'zht': '計費'}[lang]
    return [(heading, intro.format(discount=_billing.ANNUAL_DISCOUNT, free_days=_billing.FREE_ACCESS_DAYS))] + [
        (f"{_billing.PLANS[plan]['name']} · {price_format.format(price=_billing.PLANS[plan]['monthly'])}",
         separator.join(translations.get(feature, feature) for feature in _billing.plan_features(plan, export_only)))
        for plan in ('starter', 'pro', 'business')]


def _language(handler):
    query = parse_qs(urlsplit(handler.path).query)
    wanted = (query.get('lang') or query.get('locale') or [''])[0].lower()
    if wanted in TEXT:
        return wanted
    if wanted.startswith('zh'):
        return 'zht' if re.match(r'zh[-_](tw|hk|mo|hant)', wanted) else 'zh'
    if wanted[:2] in TEXT:
        return wanted[:2]
    accept = (handler.headers.get('Accept-Language') or '').lower()
    if re.match(r'zh[-_](tw|hk|mo|hant)', accept):
        return 'zht'
    return 'fr' if accept.startswith('fr') else 'zh' if accept.startswith('zh') else 'en'


def render(kind, lang):
    t = TEXT[lang]
    contact = (f'<a href="mailto:{html.escape(SUPPORT_EMAIL)}">{html.escape(SUPPORT_EMAIL)}</a>'
               if SUPPORT_EMAIL else html.escape(t['no_contact']))
    values = {'publisher': html.escape(PUBLISHER), 'address': html.escape(ADDRESS), 'site': html.escape(SITE), 'retention': _retention(), 'date': UPDATED}
    title = t[f'{kind}_title']
    docs = (f'<a href="/privacy?lang={lang}">{html.escape(t["privacy_title"])}</a> · '
            f'<a href="/support?lang={lang}">{html.escape(t["support_title"])}</a> · '
            f'<a href="/pricing?lang={lang}">{html.escape(t["pricing_title"])}</a>')
    export_only = cfg.env('SHOPIFY_EXPORT_ONLY') == '1'
    content = pricing_sections(lang, export_only) if kind == 'pricing' else t[kind]
    if export_only and kind in ('privacy','support','pricing'):
        note={'fr':('Mode de publication','Google Search et TikTok Ads sont disponibles en export JSON. Aucune campagne n’est publiée automatiquement. Les connexions directes aux régies sont désactivées dans cette version Shopify.'),
              'en':('Publishing mode','Export Google Search and TikTok Ads drafts as JSON. No automatic publishing. Direct ad account connections are disabled in this Shopify version.'),
              'zh':('发布方式','可将 Google Search 和 TikTok Ads 草稿导出为 JSON。此 Shopify 版本不自动发布，也不直接连接广告账户。'),
              'zht':('發佈方式','可將 Google Search 與 TikTok Ads 草稿匯出為 JSON。此 Shopify 版本不會自動發佈，也不直接連線廣告帳戶。')}
        content = [note[lang], *content]
    if kind == 'about' and export_only:
        content = [_EXPORT_ABOUT[lang], *content[-3:]]
    sections = ''.join(
        f'<h2>{html.escape(head)}</h2><p>{html.escape(body.replace("{contact}", "§").replace("{docs}", "¤")).format(**values).replace("§", contact).replace("¤", docs)}</p>'
        for head, body in content)
    names = {'fr': 'Français', 'en': 'English', 'zh': '简体中文', 'zht': '繁體中文'}
    links = ' · '.join(f'<a href="?lang={code}">{name}</a>' for code, name in names.items() if code != lang)
    return (f'<!doctype html><html lang="{ {"zht": "zh-Hant", "zh": "zh-Hans"}.get(lang, lang)}"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} · Diffuséo Ads</title>'
            '<style>body{margin:0;font:16px/1.6 system-ui;color:#192439;background:#f5f7fb}'
            'html:lang(zh){font-family:"PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif}main{max-width:760px;margin:0 auto;padding:40px 22px}h1{font-size:28px;margin:0 0 4px}'
            'h2{font-size:18px;margin:28px 0 6px}small{color:#5b6475}a{color:#1d4ed8}'
            'nav{margin-top:36px;font-size:14px}</style>'
            f'<main><h1>{title}</h1><small>Diffuséo Ads · {t["updated"].format(**values)}</small>{sections}'
            f'<nav>{links}</nav></main></html>')


ROUTES = {'/privacy': 'privacy', '/confidentialite': 'privacy', '/support': 'support', '/about': 'about', '/a-propos': 'about', '/pricing': 'pricing', '/tarifs': 'pricing'}


def handle_legal(handler):
    kind = ROUTES.get(urlsplit(handler.path).path)
    if not kind:
        return False
    body = render(kind, _language(handler)).encode('utf-8')
    handler.reply(200, body, 'text/html; charset=utf-8')
    return True
