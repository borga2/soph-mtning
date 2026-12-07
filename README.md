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

1. Skapa kalendern: i Google Kalender, "Andra kalendrar" → "+" → "Skapa ny
   kalender", namn "Sophämtning".
2. Skapa ett tjänstekonto: på console.cloud.google.com, skapa ett projekt,
   aktivera "Google Calendar API", gå till "IAM och administratör" →
   "Tjänstekonton" → skapa ett konto → "Nycklar" → "Lägg till nyckel" → JSON.
   Spara filen som `service-account.json` i den här mappen.
3. Dela kalendern med tjänstekontot: i kalenderns inställningar under "Dela
   med specifika personer", lägg till tjänstekontots e-postadress (slutar på
   `iam.gserviceaccount.com`) med behörigheten "Göra ändringar i händelser".
4. Kopiera kalender-id från "Integrera kalender" i samma inställningar.
   Kopiera `config.example.json` till `config.json` och klistra in id:t.
5. På finrak:

       python3 -m venv .venv
       .venv/bin/pip install -r requirements.txt
       .venv/bin/python sophamtning.py --dry-run
       .venv/bin/python sophamtning.py --sync

Nyckelfilen `service-account.json` ger tillgång till de kalendrar du delar med
kontot. Behåll den bara på finrak.
