# Redmi runtime

These are copies of the server-specific files in ~/server/mi and the upload Worker.
Keep ~/.config/mi outside application releases, readable only by the Termux account.

- mi-backup runs python backup.py under Termux runit. It backs up mi_attendance on first start, then seven days after each successful upload. It retries after 15 minutes and checks for overdue work on restart. Keep Termux services running.
- Inspect ~/.config/mi/latest.json for the last verified upload and ~/.config/mi/last-error for failures. No automatic deletion is configured.
- Restore by downloading the dump from the private mi-redmi-pg-backups bucket. Verify its SHA-256 against the saved receipt, then run pg_restore --exit-on-error --no-owner -d NEW_EMPTY_DATABASE FILE.dump. Verify restored data before switching databases.
- The upload Worker uses DB (R2) and KEY (Secrets Store MI_BACKUP_UPLOAD_KEY). It accepts PUT only, generates object names and checks the supplied SHA-256.
- mi-api runs ./linux /usr/bin/env PYTHONHOME=/opt/python/usr LD_LIBRARY_PATH=/opt/python/usr/lib /opt/python/usr/bin/python3 serve.py from ~/server/mi. It requires Alpine ARM64 Python 3.12 with packages under /opt/mi. The runtime binds the Termux PostgreSQL socket and the API key file. Serve the frontend at /attendance/ with window.location.origin as its API default.
- Clients send X-API-Key over HTTPS or a private tunnel. Keep keys out of URLs and source control. Rotation requires updating both the Secrets Store entry and the matching private file (api-key or upload-key). Restart mi-api after rotating MI_API_KEY.

## Continuous delivery

GitHub Actions runs Redmi CI on main pushes and pull requests. On Redmi, the
mi-release runit service runs release.py from ~/server/mi every three minutes.
It checks the public repository over HTTPS and requires a successful push run
of redmi.yml for the exact main tip. Treat write access to main as deployment
access. No GitHub token or SSH key is required on the runner or device.

The source directory is a shallow, no-checkout clone of the public repository.
The installed linux wrapper mounts the selected release at /app. The installed
mi-api/run is api.run. Each release includes backend, workflows, pyproject.toml
and serve.py. Tests run on the installed ARM runtime before switching current.
The service briefly restarts, then checks authenticated status and PostgreSQL.
Only the active application is retained. The current symlink points to app-a
or app-b. The other directory exists temporarily for deployment and rollback.
After a successful health check the old copy is deleted. If the check fails,
the service switches back and removes the failed build. Rerun CI to retry a
rejected build. To revert later, revert the commit on main and let CI deploy it.
Database backups are independent of application cleanup.

Inspect with these commands on Redmi:

    cd ~/server/mi
    sv status "$PREFIX/var/service/mi-release" "$PREFIX/var/service/mi-api"
    readlink current
    cat current/.revision
    tail release.log

Install dependencies on the device before merging changes that require new
packages. Schema migrations, secrets, the backup Worker, the polling service
and runit launchers are managed separately. Keep them outside the release.
