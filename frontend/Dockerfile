FROM node:22-alpine AS build

WORKDIR /app
COPY package*.json ./
RUN npm ci --no-audit --no-fund

COPY public ./public
COPY src ./src
COPY index.html vite.config.ts tsconfig.json tailwind.config.js postcss.config.js ./

ARG REACT_APP_API_URL=http://localhost:8000
ARG VITE_API_URL=http://localhost:8000
ENV REACT_APP_API_URL=$REACT_APP_API_URL
ENV VITE_API_URL=$VITE_API_URL
ENV CI=true

RUN npm run build

FROM nginx:1.27-alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/build /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
