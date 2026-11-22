FROM node:22-alpine AS builder
WORKDIR /build
COPY package.json tsconfig.json ./
RUN npm install
COPY src ./src
RUN npm run build

FROM node:22-alpine AS runtime
RUN addgroup -S appgroup && adduser -S appuser -G appgroup
WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev
COPY --from=builder /build/dist ./dist
RUN chown -R appuser:appgroup /app
USER appuser
EXPOSE 8081
CMD ["node", "dist/server.js"]
