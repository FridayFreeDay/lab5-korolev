{
  "realm": {{ .Values.realm | toJson }},
  "enabled": true,
  "sslRequired": "none",
  "accessTokenLifespan": {{ .Values.accessTokenLifespanSeconds }},
  "clients": [
    {
      "clientId": {{ .Values.client.id | toJson }},
      "name": "Library System",
      "enabled": true,
      "protocol": "openid-connect",
      "publicClient": false,
      "clientAuthenticatorType": "client-secret",
      "secret": {{ required "client.secret обязателен" .Values.client.secret | toJson }},
      "directAccessGrantsEnabled": true,
      "standardFlowEnabled": false,
      "implicitFlowEnabled": false,
      "serviceAccountsEnabled": false
    }
  ],
  "users": [
    {
      "username": {{ .Values.user.username | toJson }},
      "enabled": true,
      "email": {{ .Values.user.email | toJson }},
      "emailVerified": true,
      "firstName": {{ .Values.user.firstName | toJson }},
      "lastName": {{ .Values.user.lastName | toJson }},
      "requiredActions": [],
      "credentials": [
        {
          "type": "password",
          "value": {{ required "user.password обязателен" .Values.user.password | toJson }},
          "temporary": false
        }
      ]
    }
  ]
}
