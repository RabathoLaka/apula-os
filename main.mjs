import { config, makeServer } from './server.mjs';
const port=Number(process.env.PORT||4178);
if(!Number.isSafeInteger(port)||port<1024||port>65535)throw Error('PORT must be 1024–65535.');
const {server,shutdown}=makeServer(config());
server.listen(port,'127.0.0.1',()=>console.log('Apula OS • http://127.0.0.1:'+port));
for(const sig of ['SIGTERM','SIGINT'])process.once(sig,()=>void shutdown());
