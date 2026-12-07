# Sophämtning till Google Kalender

Skriptet hämtar sophämtningsschemat för en adress från Nacka vatten och avfall
(samma tjänst som appen använder) och lägger in hämtningarna kl. 07–10, utan
påminnelse, i en egen Google-kalender som heter "Sophämtning".

Tjänsten ger bara nästa hämtning per avfallstyp. Skriptet räknar fram kommande
hämtningar ett år framåt (varannan vecka för Mat/Rest och Plast/Papper) och
rättar sig efter tjänsten varje gång det körs. Glas läggs in när tjänsten visar
nästa tömning. Skriptet ändrar bara händelser som det själv har skapat.

## Prova utan Google

    python3 sophamtning.py --dry-run           # listar hämtningarna
    python3 sophamtning.py --ics sop.ics       # skriver en kalenderfil

## Koppla till Google Kalender (görs en gång)

Skriptet loggar in som du själv (OAuth). Då skriver det i kalendern med dina
egna rättigheter, och kalendern behöver inte delas med någon.

### 1. Kalendern

Skapa en kalender som heter "Sophämtning" i Google Kalender ("Andra kalendrar"
→ "+" → "Skapa ny kalender"). Kopiera kalender-id:t från "Integrera kalender"
i kalenderns inställningar. I Workspace ser det ut ungefär som
`c_...@group.calendar.google.com`.

### 2. En OAuth-klient i Google Cloud

På [console.cloud.google.com](https://console.cloud.google.com):

1. Skapa ett projekt, eller använd ett du redan har.
2. "API:er och tjänster" → "Bibliotek" → aktivera **Google Calendar API**.
3. "Google Auth Platform" (eller "OAuth-samtyckesskärm") → kom igång. Välj
   målgruppen **Intern**. Det går i Workspace, och då slutar inloggningen inte
   gälla efter sju dagar, vilket den gör med "Extern" i testläge.
4. "Klienter" (eller "Inloggningsuppgifter") → "Skapa klient" →
   programtyp **Datorprogram** (Desktop app).
5. Ladda ner JSON-filen och spara den som `client_secret.json` i den här mappen
   på finrak.

### 3. Inställningar och installation på finrak

    cp config.example.json config.json   # klistra in calendar_id
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt

### 4. Logga in (en gång)

finrak har ingen webbläsare. Logga därför in genom en ssh-tunnel från en dator
som har en:

    # på din dator
    ssh -L 8085:localhost:8085 bjorn@finrak

    # i ssh-sessionen, på finrak
    cd ~/sophamtning
    .venv/bin/python sophamtning.py --login

Skriptet skriver ut en länk. Öppna den i webbläsaren på din dator, logga in med
kontot som äger kalendern och godkänn. Google skickar dig vidare till
`localhost:8085`, och tunneln för det vidare till finrak. Skriptet sparar
`token.json` och förnyar den själv efter det.

**Utan ssh-tunnel:** kör `--login` på en dator med webbläsare, i en kopia av
mappen med samma `client_secret.json`. Kopiera sedan `token.json` till
`~/sophamtning` på finrak.

### 5. Testa

    .venv/bin/python sophamtning.py --dry-run
    .venv/bin/python sophamtning.py --sync
    .venv/bin/python sophamtning.py --list   # visar vad som ligger i kalendern

`client_secret.json` och `token.json` ger tillgång till din kalender. Behåll
dem bara på finrak (de står i `.gitignore`).

### Alternativ: tjänstekonto

Om du hellre vill använda ett tjänstekonto: sätt `"auth": "service_account"` i
`config.json`, lägg nyckelfilen som `service-account.json` och dela kalendern
med tjänstekontots adress med rätten "Göra ändringar i händelser". I Workspace
kan delning med externa adresser vara spärrad, och då är OAuth enklare.
