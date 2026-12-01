# Zenarr

Created by LeoLeandro and Nova

Zenarr est une application auto-hébergée de suivi des statistiques du compte C411 et de gestion simulée du partage de contenus autorisés avec qBittorrent.

## Fonctionnalités

- Tableau de bord : solde ZEN, niveau, bonus et historique des gains du compte.
- Connexions C411, Torznab (capacités de l’API) et qBittorrent.
- Configuration des connexions depuis le navigateur.
- Inventaire qBittorrent, détection des doublons et statistiques de stockage.
- Sélection des catégories Torznab par cases à cocher.
- Simulation sur manifeste de contenus explicitement autorisés, sans téléchargement réel.
- Paramètres persistants dans SQLite.

## Installation rapide

Clonez le dépôt sur le NAS, puis copiez le fichier `.env.example` vers `.env`. Définissez un mot de passe administrateur unique et renseignez les identifiants des services, ou configurez-les depuis l’interface web.

```sh
cp .env.example .env
# Modifier .env localement avant le démarrage
docker compose up -d --build
docker compose logs -f zenarr
```

Le port 8095 est lié à localhost par défaut pour des raisons de sécurité. Utilisez un tunnel SSH ou un proxy inverse HTTPS de confiance. Connectez-vous avec l’identifiant `admin` et le mot de passe `ZENARR_PASSWORD`. N’exposez pas directement le service sur Internet.

Consultez le [guide d’installation](docs/installation.md) pour les détails.

## Paramètres et simulation

| Paramètre | Valeur par défaut |
| --- | --- |
| Taille minimale | 3 Go |
| Taille maximale | 4 Go |
| Quota | 10 To |
| Réserve disque | 2 To |
| Téléchargements simultanés simulés | 10 |
| Intervalle | 15 minutes |
| Catégorie qBittorrent | Divers |
| Freeleech | Priorité |

Les unités des seuils sont décimales. L’inventaire permet de préremplir les données de simulation ; l’espace disponible n’est retenu automatiquement que si le chemin de la catégorie correspond au chemin par défaut de qBittorrent.

Les catégories Torznab sont affichées par nom, sans doublons d’identifiants. XXX est désélectionnée par défaut. Les anciens manifestes natifs C411 excluent XXX et Nulled et conservent leurs règles propres tant que la correspondance des catégories n’est pas établie.

## État du développement

Version alpha en lecture seule. La découverte automatique, les ajouts de torrents et le planificateur ne sont pas opérationnels. Les gains ZEN sont ceux du compte entier. L’historique est enregistré par tranches de cinq minutes ; il faut au moins 24 heures de données pour afficher les gains sur 24 heures.

Les connexions et plusieurs scénarios de simulation ont été testés sur un NAS UGREEN. La nouvelle interface des catégories reste à valider sur cette installation.

GitHub Actions est configuré pour exécuter les tests unitaires et publier les images AMD64 et ARM64 sur GHCR après réussite des tests. Vérifiez la publication avant d’utiliser une nouvelle image. La compilation locale reste une solution de repli.

## Problèmes connus

### Échec de connexion à C411 — résolution DNS sur Freebox et UGREEN UGOS

Si Zenarr signale une erreur de connexion à C411 alors que qBittorrent et les autres services Internet fonctionnent, vérifiez la résolution DNS sur le NAS :

```sh
nslookup c411.org
cat /etc/resolv.conf
```

Sur l’installation Freebox et UGREEN UGOS testée, l’adresse DNS du routeur (192.168.1.254 sur ce réseau) faisait partie de la configuration d’origine. Les requêtes pour C411 via ce résolveur renvoyaient les adresses de bouclage 127.0.0.1 et ::1, provoquant un refus de connexion TCP sur le port 443 avant même l’authentification API.

Un navigateur sur un autre appareil peut se comporter différemment en raison de son résolveur ou de son cache DNS.

Vérifiez les paramètres DNS du routeur et d’UGOS, notamment les serveurs fournis par DHCP et ceux configurés manuellement. Déterminez si la réponse de bouclage provient d’un filtrage intentionnel ou d’une erreur de configuration. Supprimez les entrées DNS obsolètes ou involontaires via les interfaces officielles lorsque cela est approprié et autorisé. Sur l’installation testée, le renouvellement du bail DHCP n’a pas suffi : un redémarrage propre du NAS a été nécessaire pour appliquer la configuration mise à jour.

Après toute modification réseau autorisée, vérifiez à nouveau la résolution DNS et testez la connexion C411 dans Zenarr. Ne modifiez pas directement le fichier /etc/resolv.conf généré automatiquement. Ce constat est propre à l’installation testée et ne signifie pas que toutes les Freebox ou installations UGOS présentent ce comportement.

## Sécurité

Ne publiez jamais vos identifiants ou clés API dans le dépôt. Révoquez toute clé précédemment exposée et protégez le volume de configuration ainsi que ses sauvegardes.
