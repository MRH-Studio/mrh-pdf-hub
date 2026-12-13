const admin = db.getSiblingDB("admin");
if (!admin.auth("mrh_root", process.env.MONGO_ROOT_PASSWORD))
  throw Error("Root authentication failed");
try {
  rs.status();
} catch (error) {
  if (error.code !== 94 && error.codeName !== "NotYetInitialized") throw error;
  const result = rs.initiate({
    _id: "rs0",
    members: [{ _id: 0, host: "mongo:27017" }],
  });
  if (!result.ok) throw Error("Could not initialize Project-2 replica set");
}
for (let attempt = 0; attempt < 120 && !db.hello().isWritablePrimary; attempt++)
  sleep(1000);
if (!db.hello().isWritablePrimary) throw Error("Primary election timed out");
const app = db.getSiblingDB("mrh_pdf_hub");
if (!app.getUser("mrh_app"))
  app.createUser({
    user: "mrh_app",
    pwd: process.env.MONGO_APP_PASSWORD,
    roles: ["readWrite", "dbAdmin"],
  });
if (!admin.getUser("mrh_backup"))
  admin.createUser({
    user: "mrh_backup",
    pwd: process.env.MONGO_BACKUP_PASSWORD,
    roles: ["backup"],
  });
