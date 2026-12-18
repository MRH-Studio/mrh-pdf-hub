# Atlas and private-file recovery

The backup worker uses the selected database in `MONGO_URI` and writes compressed archives and SHA-256 sidecars under `~/data/Project-2/Backups/MongoDB/`. Its service UID owns the directory. Set restrictive filesystem permissions and encrypt the owner-controlled backup destination. Credentials pass to Database Tools in a short-lived private configuration file. Every six hours the worker attempts a scoped dump, checks the gzip stream and archive format, publishes the completed pair, then retains the newest three successful logical archives. Historical local-server archives and old database files require separate custody.

**Consistency**. A running application can change multiple collections or files during a logical dump. For a coordinated recovery point, enter maintenance mode, drain work, stop all Project-2 writers including workers and housekeeping, and copy matching private files, configuration and DATA_KEY while writes are quiesced. From the source checkout run `docker compose run --rm --no-deps backup once`. Keep the original installation intact until the restored state is accepted.

**Restore rehearsal**. Use a dedicated Atlas project and an empty destination database named `mrh_restore_<name>`. In a private recovery environment file set MONGO_URI to that destination, grant readWrite and dbAdmin there, and set the other Compose keys. Then run:

```sh
docker compose --env-file /secure/recovery.env run --rm --no-deps backup restore \
  --archive /backups/<archive>.archive.gz --source mrh_pdf_hub
```

Restore verifies the checksum, limits and remaps namespaces, refuses existing collections and validates the restored settings and 44 policies. After a partial restore, inspect the target and use a new empty namespace for a retry. Compare users, orders, jobs, subscriptions, file paths and financial totals. Restore the matching uploads, proofs, receipts and encryption key before opening private downloads or checkout. Logical dumps omit users/roles, organization configuration and private filesystem data.

**Plan support**. The scoped logical path uses neither oplog capture nor oplog replay. Free and Flex tiers restrict those options. Flex provides daily managed snapshots. Free backup availability and paid preview eligibility depend on the account. Dedicated tiers offer additional policy and recovery options. Check the selected tier, role permissions, transaction support and actual recovery point in Atlas. Enable billed backup features only with owner approval. [Free tier limits](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/) and [Flex backups](https://www.mongodb.com/docs/atlas/backup/cloud-backup/flex-cluster-backup/).

**Existing installation**. This revision does not migrate local data. Inventory and preserve old MongoDB volumes, keys and complete archive sets before changing the service contract. Perform an owner-approved rehearsal and reconcile both databases and files before directing production at Atlas. Database cutover is a separate maintenance operation. Application-image rollback alone cannot move post-cutover writes back to the old database.
