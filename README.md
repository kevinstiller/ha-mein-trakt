# Mein Trakt

Verbindet ein Trakt-Konto mit Home Assistant.

Mein Trakt nutzt Trakt, wird von Trakt aber weder unterstützt noch zertifiziert. Name und Logo gehören trakt, inc.

## Sensoren

- **Listen:** Kommende Folgen, Kommende Filme, Als Nächstes, Film-Watchlist. Das Attribut `data` hat das Format der Upcoming Media Card.
- **Statistik:** Gesehene Filme, Gesehene Serien, Gesehene Folgen, Sehzeit. Die fertige Statistik gibt Trakt nur an VIP-Konten heraus; bei allen anderen zählt Mein Trakt den Verlauf. Die Sehzeit ist dann ein Näherungswert aus der üblichen Länge einer Folge.

Titel erscheinen in der Sprache von Home Assistant, wenn Trakt eine Übersetzung hat. Poster speichert Home Assistant zwischen.

## Einrichtung

1. Unter <https://app.trakt.tv/settings/apps/api> eine App vom Typ „Development“ anlegen, Redirect URI: `https://my.home-assistant.io/redirect/oauth`
2. Dieses Repository im Store als benutzerdefiniertes Repository vom Typ „Integration“ hinzufügen, installieren und Home Assistant neu starten.
3. Unter **Einstellungen > Geräte & Dienste** „Mein Trakt“ hinzufügen, die Client-ID eintragen und bei Trakt anmelden. Ein Client Secret wird nicht gebraucht.

Zeitraum und Länge der Listen lassen sich in den Optionen der Integration ändern.

## Tests

```
python -m unittest discover -s tests
```
