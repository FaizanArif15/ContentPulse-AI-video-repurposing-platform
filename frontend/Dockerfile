FROM node:24-slim

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm install

COPY . .

EXPOSE 6173

CMD ["npm", "run", "dev"]
