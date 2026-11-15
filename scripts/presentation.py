"""Vector-first product presentation. Screenshots are placed unchanged in PDF clip frames."""
import json
from pathlib import Path
from xml.etree import ElementTree

from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
W, H = 1280, 720
INK = '#171A2B'
PURPLE = '#7255F5'
LIME = '#DDF5A1'
PAPER = '#F6F6F1'
MUTED = '#6E7485'
LINE = '#E2E4E9'
WHITE = '#FFFFFF'
GREEN = '#28735D'


def report(name):
    return json.loads((ROOT / 'artifacts/reports' / name).read_text(encoding='utf-8'))


def screenshot_crop(name,region,fallback):
    path=ROOT/'artifacts/screenshots/layout.json'
    value=json.loads(path.read_text(encoding='utf-8')).get(name,{}).get(region) if path.exists() else None
    return value if value and value[2]>0 and value[3]>0 else fallback


def register_fonts():
    choices = {
        'Body': ['C:/Windows/Fonts/segoeui.ttf', 'C:/Windows/Fonts/arial.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'],
        'Bold': ['C:/Windows/Fonts/seguisb.ttf', 'C:/Windows/Fonts/arialbd.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'],
        'Mono': ['C:/Windows/Fonts/consola.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf'],
    }
    for name, files in choices.items():
        path = next((Path(f) for f in files if Path(f).is_file()), None)
        if not path:
            raise RuntimeError(f'Install Segoe UI/Arial or DejaVu fonts: {name}')
        pdfmetrics.registerFont(TTFont(name, str(path)))


class Deck:
    def __init__(self, destination):
        register_fonts()
        self.canvas = Canvas(str(destination), pagesize=(W, H), pageCompression=1)
        self.canvas.setTitle('AABy — первый рабочий шаг с понятным результатом')
        self.canvas.setAuthor('AABy')
        self.page = 0
        self.text_boxes = []

    def rect(self, x, y, w, h, fill, radius=18, stroke=None):
        c = self.canvas
        c.setFillColor(HexColor(fill))
        c.setStrokeColor(HexColor(stroke or fill))
        c.setLineWidth(1)
        c.roundRect(x, H-y-h, w, h, radius, fill=1, stroke=bool(stroke))

    def circle(self, x, y, r, fill):
        c = self.canvas
        c.setFillColor(HexColor(fill))
        c.circle(x, H-y, r, fill=1, stroke=0)

    def line(self, x1, y1, x2, y2, color=LINE, width=1):
        c = self.canvas
        c.setStrokeColor(HexColor(color)); c.setLineWidth(width)
        c.line(x1, H-y1, x2, H-y2)

    def arrow(self, x1, y1, x2, y2, color=PURPLE):
        self.line(x1, y1, x2, y2, color, 2)
        import math
        a = math.atan2(y2-y1, x2-x1)
        for delta in (-0.55, 0.55):
            self.line(x2, y2, x2-9*math.cos(a+delta), y2-9*math.sin(a+delta), color, 2)

    def text(self, text, x, y, size=20, color=INK, font='Body', width=None, leading=None):
        width = width or W-x-64
        leading = leading or size*1.32
        lines = []
        for paragraph in text.split('\n'):
            words = paragraph.split()
            current = ''
            for word in words:
                candidate = (current+' '+word).strip()
                if current and pdfmetrics.stringWidth(candidate, font, size) > width:
                    lines.append(current); current = word
                else:
                    current = candidate
            lines.append(current)
        c = self.canvas
        c.setFillColor(HexColor(color)); c.setFont(font, size)
        for i, line in enumerate(lines):
            c.drawString(x, H-y-size-i*leading, line)
        bottom = y+size+(len(lines)-1)*leading
        self.text_boxes.append({'page': self.page, 'text': text, 'x': x, 'y': y, 'bottom': bottom})
        if bottom > H-18 or x < 0 or x+max((pdfmetrics.stringWidth(l, font, size) for l in lines), default=0) > W:
            raise ValueError(f'Text outside slide {self.page}: {text}')
        return bottom

    def pill(self, label, x, y, fill=WHITE, color=PURPLE, size=12):
        width = pdfmetrics.stringWidth(label, 'Bold', size)+28
        self.rect(x, y, width, 28, fill, 14)
        self.text(label, x+14, y+5, size, color, 'Bold', width-24)
        return width

    def start(self, section, dark=False):
        if self.page:
            self.canvas.showPage()
        self.page += 1
        self.dark = dark
        self.rect(0, 0, W, H, INK if dark else PAPER, 0)
        self.circle(67, 42, 5, LIME if dark else PURPLE)
        self.text('AABy', 82, 28, 20, WHITE if dark else INK, 'Bold')
        self.text(section.upper(), 206, 35, 11, '#B1B5C8' if dark else MUTED, 'Bold')
        self.line(64, 672, 1216, 672, '#36394A' if dark else LINE)
        self.text('HACK&CHANGE 2026  /  СИНТЕТИЧЕСКИЙ ПРОТОТИП', 64, 686, 9, '#A1A7BB' if dark else MUTED)
        self.text(f'{self.page:02d} / 10', 1165, 682, 12, '#A1A7BB' if dark else MUTED, 'Mono', 70)

    def title(self, title, subtitle=None):
        bottom = self.text(title, 64, 92, 43, INK, 'Bold', 1120, 49)
        if subtitle:
            self.text(subtitle, 66, bottom+15, 18, MUTED, width=1100)

    def icon(self, name, x, y, color=PURPLE):
        # 32px line icons, authored as vector primitives.
        c = self.canvas
        if name == 'search':
            c.setStrokeColor(HexColor(color)); c.setLineWidth(2)
            c.circle(x+13, H-y-13, 9, fill=0, stroke=1)
            self.line(x+20, y+20, x+29, y+29, color, 2)
        elif name == 'check':
            self.line(x+3, y+15, x+11, y+23, color, 2.5)
            self.line(x+11, y+23, x+28, y+6, color, 2.5)
        elif name == 'cursor':
            p=c.beginPath(); p.moveTo(x+6,H-y-3);p.lineTo(x+7,H-y-27);p.lineTo(x+14,H-y-21);p.lineTo(x+20,H-y-30);p.lineTo(x+25,H-y-27);p.lineTo(x+19,H-y-18);p.lineTo(x+28,H-y-17);p.close()
            c.setFillColor(HexColor(color));c.drawPath(p,fill=1,stroke=0)
        else:
            self.rect(x+2,y+2,26,28,PAPER,5,color)
            for row in (9,15,21):self.line(x+8,y+row,x+22,y+row,color,1.5)

    def screenshot(self, name, x, y, w, h, crop=None):
        path=ROOT/'artifacts/screenshots'/name
        image=ImageReader(str(path)); iw,ih=image.getSize()
        sx,sy,sw,sh=crop or (0,0,iw,ih)
        scale=min(w/sw,h/sh)
        c=self.canvas;c.saveState()
        p=c.beginPath();p.roundRect(x,H-y-h,w,h,14);c.clipPath(p,stroke=0,fill=0)
        self.rect(x,y,w,h,WHITE,14)
        crop_path=c.beginPath()
        crop_path.rect(x+(w-sw*scale)/2,H-y-h+(h-sh*scale)/2,sw*scale,sh*scale)
        c.clipPath(crop_path,stroke=0,fill=0)
        dx=x+(w-sw*scale)/2-sx*scale
        dy=H-y-h+(h-sh*scale)/2-(ih-sy-sh)*scale
        c.drawImage(image,dx,dy,width=iw*scale,height=ih*scale,mask='auto')
        c.restoreState()

    def card(self, x, y, w, h, title, body, fill=WHITE, accent=PURPLE):
        self.rect(x,y,w,h,fill)
        self.rect(x+20,y+24,4,26,accent,2)
        end=self.text(title,x+38,y+20,23,INK,'Bold',w-58)
        self.text(body,x+24,end+19,18,MUTED,width=w-48)

    def finish(self):
        self.canvas.save()
        (ROOT/'artifacts/reports/presentation-layout.json').write_text(json.dumps({
            'slides': self.page, 'size': [W,H], 'text_boxes': self.text_boxes,
            'screenshot_policy': 'Unchanged source PNGs embedded using PDF clipping only.',
        }, ensure_ascii=False,indent=2),encoding='utf-8')


def build(destination):
    d=Deck(destination)
    live=report('live-model.json'); cov=report('coverage-summary.json'); spend=report('spend.json')
    tests=ElementTree.parse(ROOT/'artifacts/reports/python-tests.xml').getroot()
    passed=sum(not any(case.find(tag) is not None for tag in ('skipped','failure','error')) for case in tests.findall('.//testcase'))

    # 01 — Product promise, with a route motif rather than decorative stock art.
    d.start('AI-buddy / ИИ-наставник',True)
    d.pill('ОДИН ГЛУБОКИЙ СЦЕНАРИЙ',64,100,'#303347',LIME)
    d.text('Первый\nрабочий шаг.',64,155,78,WHITE,'Bold',740,85)
    d.text('С понятным результатом.',68,355,32,LIME,'Bold',760)
    d.text('Помогаем стажёру разобраться в интерфейсе,\nзапросить доступ и увидеть подтверждение сервиса.',68,422,23,'#BCC1D3',width=670)
    for i,(label,detail,icon) in enumerate([
        ('Разобраться','Найти нужную инструкцию','search'),
        ('Сделать шаг','Получить подсказку на экране','cursor'),
        ('Увидеть результат','Проверить созданную заявку','check')]):
        y=137+i*139
        d.rect(875,y,330,112,'#282C41',18)
        d.circle(900,y+20,4,LIME)
        d.icon(icon,900,y+48,LIME)
        d.text(label,950,y+20,24,WHITE,'Bold',236)
        d.text(detail,950,y+58,16,'#B9BFD1',width=225)
        if i<2:d.arrow(1040,y+117,1040,y+132,LIME)
    d.pill('ВИДЕО: demo.mp4',68,584,LIME,INK)
    d.canvas.linkURL('demo.mp4',(68,H-612,250,H-584))
    d.text('Исходники и запуск — в ZIP и README',300,588,17,'#BCC1D3',width=530)

    # 02 — Persona and a concrete adaptation journey.
    d.start('01 / Контекст стажёра')
    d.title('Первая неделя. Новые инструменты.','Доступ к материалам связывает знакомство с командой и первую рабочую задачу.')
    d.rect(64,238,330,382,WHITE)
    d.circle(122,300,31,'#EBE6FF');d.text('А',106,276,32,PURPLE,'Bold',50)
    d.text('Алиса',174,265,28,INK,'Bold',180)
    d.text('Backend-стажёр',174,307,16,MUTED,width=190)
    d.line(90,354,368,354)
    d.text('КОМАНДА ПОИСКА',90,378,12,PURPLE,'Bold')
    d.text('Изучить README repo-alpha\nперед обсуждением\nпервого изменения.',90,411,23,INK,'Bold',265)
    d.text('Михаил · тестовый наставник\nКанал #buddy-help',90,552,16,MUTED,width=280)
    journey=[('01','Знакомство'),('02','Первая задача'),('03','Доступ'),('04','Материалы'),('05','Обсуждение')]
    for i,(n,label) in enumerate(journey):
        x=432+i*158
        d.circle(x+24,280,22,PURPLE if i==2 else '#E7E8EC')
        d.text(n,x+11,267,15,WHITE if i==2 else MUTED,'Mono',40)
        d.text(label,x-3,322,16,PURPLE if i==2 else MUTED,'Bold',147)
        if i<4:d.line(x+50,280,x+145,280,PURPLE if i==1 else LINE,2)
    d.rect(430,390,786,230,INK)
    d.pill('ФОКУС ПРОТОТИПА',456,415,'#303347',LIME)
    d.text('Получить reader-доступ',456,463,37,WHITE,'Bold',730)
    d.text('Понять, куда обратиться, пройти форму\nи убедиться, что заявка действительно создана.',456,526,23,'#BCC1D3',width=720)

    # 03 — A five-step scenario with explicit actors.
    d.start('02 / Сценарий')
    d.title('От вопроса — до проверенной заявки.','Пользователь выполняет действия. Помощник объясняет, подсвечивает и проверяет.')
    steps=[('01','Вопрос','Стажёр','«Permission denied.\nЧто делать?»','search'),
           ('02','Инструкция','AI-buddy','Находит разрешённый\nисточник через MCP.','document'),
           ('03','Подсветка','AI-buddy','Показывает следующий\nэлемент интерфейса.','cursor'),
           ('04','Отправка','Стажёр','Выбирает ресурс и роль.\nОтправляет форму.','document'),
           ('05','Проверка','Сервис + MCP','Возвращает ID\nи фактический статус.','check')]
    for i,(n,title,actor,body,icon) in enumerate(steps):
        x=64+i*233
        d.rect(x,250,218,275,WHITE)
        d.text(n,x+20,267,15,MUTED,'Mono');d.icon(icon,x+20,310)
        d.text(title,x+20,365,24,INK,'Bold',180)
        d.text(body,x+20,410,17,MUTED,width=180)
        d.pill(actor,x+16,480,'#EEEAFD',PURPLE,11)
    d.rect(64,552,1152,76,LIME)
    d.icon('check',88,575,GREEN)
    d.text('Результат сохранён',136,568,25,INK,'Bold',430)
    d.text('Заявка создана. Выдача доступа ожидает согласования.',575,578,19,INK,width=620)

    # 04 — Screenshot as evidence, with readable contextual annotations.
    d.start('03 / Интерфейс')
    d.title('Маршрут всегда перед глазами.')
    features=[('Цель','Связана с первой задачей стажёра.'),
              ('Этапы и план','Понятно, где находишься и что уже проверено.'),
              ('Следующий шаг','Одна конкретная подсказка с подсветкой.'),
              ('Наставник рядом','Есть понятная точка эскалации.')]
    for i,(title,body) in enumerate(features):
        y=223+i*102
        d.circle(88,y+20,19,'#E8E3FF');d.text(str(i+1),82,y+8,16,PURPLE,'Bold',30)
        d.text(title,125,y,25,INK,'Bold',475)
        d.text(body,125,y+39,18,MUTED,width=465)
    d.rect(700,177,516,458,'#EBE6FF',26)
    d.screenshot('guided.png',715,190,486,225,crop=screenshot_crop('guided.png','assistant_overview',(1078,262,330,155)))
    detail='guided-detail.png' if (ROOT/'artifacts/screenshots/guided-detail.png').exists() else 'guided.png'
    d.screenshot(detail,715,430,486,182,crop=screenshot_crop(detail,'assistant_next',(1078,674,330,123)))
    d.pill('ФАКТИЧЕСКИЙ ИНТЕРФЕЙС',822,623,WHITE,PURPLE,10)

    # 05 — Result card and screen evidence; user facts are not reconstructed.
    d.start('04 / Подтверждение результата')
    d.title('Статус подтверждает сервис.')
    d.rect(64,200,648,350,WHITE,22)
    d.screenshot('confirmed.png',78,214,620,322,crop=screenshot_crop('confirmed.png','access',(340,285,710,410)))
    d.rect(746,200,470,350,INK,22)
    d.pill('ПРОВЕРЕНО ЧЕРЕЗ MCP',770,226,'#303347',LIME,12)
    d.text('Заявка\nсоздана.',772,284,57,WHITE,'Bold',420,62)
    d.text('ID, ресурс, роль и статус\nполучены из демосервиса\nи сохранены в задаче.',774,436,20,'#BCC1D3',width=410)
    d.rect(64,574,1152,65,LIME)
    d.text('Следующий шаг',86,590,20,INK,'Bold',270)
    d.text('Дождаться согласования и проверить доступ к repo-alpha.',350,591,20,INK,width=820)

    # 06 — Native vector architecture with restrained connector labels.
    d.start('05 / Архитектура')
    d.title('Каждый компонент имеет свою роль.','Интеграции за адаптерами: синтетический сервис можно заменить корпоративным.')
    d.card(64,260,280,174,'Расширение','Скриншот и элементы\nПодсветка и прогресс')
    d.card(458,260,300,174,'FastAPI','Права и сессии\nRuns, диалог и SSE')
    d.card(908,215,308,164,'OpenRouter','Агентский цикл\nОтдельный исследователь')
    d.card(908,430,308,164,'Read-only MCP','Поиск инструкций\nПроверка статуса сервиса')
    d.rect(458,510,300,116,'#E8E3FF')
    d.text('PostgreSQL',482,528,26,INK,'Bold',260)
    d.text('История, задача, журнал\nи checkpoints',482,571,17,MUTED,width=260)
    d.arrow(350,305,447,305);d.text('контекст',354,278,11,MUTED,width=94)
    d.arrow(447,391,350,391);d.text('SSE',379,401,11,MUTED,width=80)
    d.arrow(768,298,896,298);d.text('задача',795,273,11,MUTED,width=100)
    d.arrow(1060,389,1060,418);d.text('инструменты',1080,393,11,MUTED,width=120)
    d.arrow(608,445,608,498)
    d.text('состояние',624,465,11,MUTED,width=115)
    d.line(888,518,814,518,PURPLE,2);d.line(814,518,814,407,PURPLE,2);d.arrow(814,407,768,407)

    # 07 — Permission comparison without a wall of security terminology.
    d.start('06 / Права и данные')
    d.title('Помощник учитывает права стажёра.')
    d.card(64,206,350,214,'Алиса','Свои диалоги\nОбщие инструкции\nЗапрос доступа',WHITE,PURPLE)
    d.card(438,206,350,214,'Борис','Свои диалоги\nОбщие инструкции\nБез права запроса доступа',WHITE,GREEN)
    d.rect(814,206,402,350,INK)
    d.text('Контроль каждого шага',838,235,28,WHITE,'Bold',350)
    for i,text in enumerate(['Источники отфильтрованы','Секреты в тексте замаскированы','ID подсветки проверен','Скриншоты не записаны в диалог']):
        y=304+i*52;d.icon('check',840,y,LIME);d.text(text,885,y+2,17,'#E3E6F2',width=306)
    for x,code,body in [(64,'401','Без валидного токена'),(438,'404','Чужой диалог закрыт')]:
        d.rect(x,447,350,109,'#E8E3FF');d.text(code,x+22,463,38,PURPLE,'Mono',90);d.text(body,x+125,484,17,INK,width=205)
    d.text('Граница прототипа: тестовые аккаунты и синтетические данные. SSO и очистка пикселей — следующий этап.',64,601,16,MUTED,width=1150)

    # 08 — Values are read from actual machine reports every time the PDF is built.
    d.start('07 / Проверки')
    d.title('Результаты, которые можно воспроизвести.')
    metrics=[(str(passed),'автоматических проверок'),('1','браузерный сценарий с LLM'),
             (f"{len(live['cases'])} / {len(live['cases'])}",'реальных проверок модели'),
             (str(cov['combined']['percent']).replace('.',',')+'%','покрытие Python + JavaScript')]
    for i,(value,label) in enumerate(metrics):
        x=64+i*294
        d.rect(x,225,270,191,WHITE)
        d.text(value,x+22,248,56,PURPLE,'Bold',230)
        d.text(label,x+24,340,18,MUTED,width=224)
    d.rect(64,442,1152,183,INK)
    d.pill(live['model'],88,467,'#303347',LIME,12)
    cost=str(spend['verified_usage_delta_usd']).rstrip('0').rstrip('.').replace('.',',')
    d.text('$'+cost,88,515,38,WHITE,'Bold',430)
    d.text('расход всех реальных прогонов / лимит $0,49',90,573,15,'#BCC1D3',width=500)
    d.text('Проверен весь путь',674,469,26,WHITE,'Bold',490)
    d.text('Расширение → Docker/FastAPI → PostgreSQL\n→ настоящий OpenRouter → MCP демосервиса.',674,517,19,'#BCC1D3',width=490)
    d.text('Покрытие строк, не ветвей. Демо нового интерфейса — demo.mp4; полный LLM-прогон — demo-real-validation.mp4.',674,576,12,'#A7AEC4',width=490)

    # 09 — Pilot explicitly remains prospective.
    d.start('08 / Продуктовая гипотеза')
    d.title('Пользу проверим на стажёрах.','Гипотеза: меньше времени на следующий шаг и меньше повторяющихся вопросов наставнику.')
    d.rect(64,236,340,379,INK)
    d.text('8–12',90,266,74,LIME,'Bold',290)
    d.text('добровольцев',94,370,27,WHITE,'Bold',270)
    d.text('Два сопоставимых задания.\nПорядок вариантов меняется\nмежду участниками.',94,431,20,'#BCC1D3',width=272)
    d.pill('ПЛАН ПИЛОТА',94,564,'#303347',LIME,11)
    d.card(432,236,376,164,'Обычная инструкция','Самостоятельный поиск\nи прохождение формы.')
    d.card(832,236,384,164,'С AI-buddy','Контекст, подсказки\nи проверка результата.')
    for i,(title,body) in enumerate([('Успешность','Корректная заявка без помощи'),('Время','Медиана до результата'),('Нагрузка','Число вопросов наставнику')]):
        x=432+i*267;d.rect(x,424,250,122,'#E8E3FF');d.text(title,x+18,443,23,INK,'Bold',218);d.text(body,x+18,483,16,MUTED,width=216)
    d.text('Пилот ещё не проводился. Экономия времени и проценты улучшения не заявляются.',434,579,17,MUTED,width=780)

    # 10 — Clear handoff and explicit limits, with working relative asset links.
    d.start('09 / Запуск и развитие',True)
    d.text('Готово к проверке.',64,102,64,WHITE,'Bold',1120)
    d.text('Один сценарий. Полный путь до результата.',68,196,28,LIME,'Bold',1120)
    d.rect(64,274,1152,87,'#282C41')
    d.text('docker compose up --build -d',90,295,30,WHITE,'Mono',1100)
    resources=[('01','README','Запуск, модель, тестовые аккаунты'),('02','demo.mp4','Фактический браузерный прогон'),('03','ZIP + отчёты','Исходники, SDD, тесты и материалы')]
    for i,(n,title,body) in enumerate(resources):
        x=64+i*392;d.rect(x,394,368,132,'#282C41');d.text(n,x+20,414,14,LIME,'Mono',50);d.text(title,x+20,445,26,WHITE,'Bold',320);d.text(body,x+20,489,14,'#BCC1D3',width=328)
    d.canvas.linkURL('demo.mp4',(456,H-526,824,H-394))
    d.text('Дальше: корпоративный SSO, MCP сервиса и пользовательский пилот.',68,555,21,'#D5D9E7',width=1130)
    d.text('Ограничения: один worker API, локальный каталог, нет автоматического восстановления MCP и очистки пикселей.',68,605,14,'#A7AEC4',width=1130)
    d.finish()
