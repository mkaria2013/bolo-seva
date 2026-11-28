# The one public port: 8080. nginx sends /api and /ws to the backend and
# serves the browser application for every other path.
FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/nginx.conf
# Placeholder page until the frontend build (Person C) replaces it.
COPY html/ /usr/share/nginx/html/

EXPOSE 8080
