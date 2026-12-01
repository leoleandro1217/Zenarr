# Installation de Zenarr — version alpha

Created by LeoLeandro and Nova

Zenarr fonctionne actuellement en lecture seule : statistiques du profil C411, statistiques qBittorrent, test des capacités Torznab et simulation sur manifeste autorisé. Aucun téléchargement automatique.

## 1. Configuration

Clonez le dépôt, copiez `.env.example` vers `.env` et définissez un mot de passe long et unique dans `ZENARR_PASSWORD`. Les identifiants des connexions peuvent être renseignés dans le fichier ou depuis le navigateur.

## 2. Démarrage

```sh
docker compose up -d --build
```

Le port 8095 est lié à localhost par défaut. Depuis un poste de travail, utilisez un tunnel SSH :

```sh
ssh -L 8095:127.0.0.1:8095 USER@NAS_IP
```

Ouvrez ensuite http://localhost:8095. Vous pouvez également utiliser un proxy inverse HTTPS de confiance. N’exposez pas directement l’authentification HTTP Basic sur Internet.

## 3. Connexions API

Connectez-vous avec l’identifiant `admin` et le mot de passe `ZENARR_PASSWORD`. Dans l’onglet **Connexions**, renseignez une clé API C411 valide ainsi que l’URL, le nom d’utilisateur et le mot de passe qBittorrent. Enregistrez puis testez chaque connexion.

Le test C411 vérifie l’accès au profil. Le tableau de bord interroge le profil toutes les minutes. Pour qBittorrent, utilisez une adresse LAN accessible ou un réseau Docker partagé. L’onglet Discovery permet de tester les capacités Torznab.

## 4. Paramètres et simulation

Dans **Paramètres**, choisissez les catégories Torznab à inclure dans les manifestes autorisés et enregistrez vos choix. Les anciens manifestes natifs utilisent leurs filtres existants.

Dans **Simulation**, le bouton de récupération des données qBittorrent permet de préremplir l’inventaire et les données de capacité. Vérifiez le chemin de stockage et les données avant toute simulation. Aucun téléchargement réel n’est lancé.

## 5. Sécurité et dépannage

Les secrets sont enregistrés dans `/config/connections.json` avec les permissions 0600. Ils ne sont pas chiffrés au repos. Protégez le volume et les sauvegardes. Ne publiez jamais de secrets et révoquez les clés précédemment exposées.

En cas d’erreur C411, consultez la section [Problèmes connus](../README.md#problèmes-connus).

La découverte automatique et les téléchargements automatiques ne sont pas implémentés. Vérifiez les résultats de GitHub Actions avant d’utiliser une nouvelle image publiée. La compilation locale reste possible.
