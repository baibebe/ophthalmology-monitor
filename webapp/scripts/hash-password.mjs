import bcrypt from "bcryptjs";

const password = process.argv[2];
if (!password) {
  console.error('Использование: npm run hash -- "пароль"');
  process.exit(1);
}
const hash = bcrypt.hashSync(password, 10);
// В .env Next раскрывает `$...`, поэтому в AUTH_USERS используйте hashB64
console.log(`hash:    ${hash}`);
console.log(`hashB64: ${Buffer.from(hash).toString("base64")}`);
