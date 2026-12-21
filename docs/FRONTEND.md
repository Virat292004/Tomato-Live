# Tomato Live · Kolkata demo

## Start

From the project root in PowerShell, use Docker Desktop with Linux containers. Run `python setup.py` only if .env does not yet exist. This is a local evaluation stack. Set `ENABLE_EVAL_ACTORS=true` in .env and keep the demo ports bound to loopback.

```powershell
docker compose build api frontend
docker compose --profile frontend --profile monitoring up -d --wait
docker compose --profile frontend --profile monitoring ps
```

Open [the restaurant](http://127.0.0.1:5173/) and [Grafana](http://127.0.0.1:3000/d/tomato) side by side. No Node installation is needed to run the containers.

![Restaurant directory](screenshots/restaurants.png)

Search by restaurant, cuisine or dish. Select a restaurant to see its menu. Each kitchen has a separate bag and restaurant identity. The demo restaurants share a pickup area and the same road route to Chowringhee. Orders use mock payments.

![Customer menu](screenshots/menu.png)

## Follow a delivery

Use a single tab for the four roles. This is a role-switching demonstration. Each role uses a different API identity. A new tab can start a separate session. Tokens and the cart live in session storage. Refresh is supported. Keep the demo open during the order and finish or cancel before closing it.

1. **Customer** · Choose a restaurant, select dishes, adjust quantities in the bag, click Place order and confirm the mock payment. Prices on screen are rupees. The API receives integer paise. The menu and addresses are illustrative.
2. **Restaurant** · Accept order and mark food ready. The async worker selects the nearest eligible rider. The kitchen shows offer history.
3. **Rider** · Open this view immediately. The countdown comes from the database deadline. Accept within 30 seconds. If you miss it, the next eligible rider gets priority. With one test rider, wait for the 60-second cooldown plus retry time.
4. **Rider** · Pick up food and start the simulated ride. Switch to Customer to watch the map and ask support a question. The ride continues across views. Return to Rider after arrival and confirm delivery.
5. **Admin → This session** · Inspect session orders, mock paid value, assignment times and rider activity. **Admin → Platform** requires a separate administrator sign-in. To create an operator intentionally, run `docker compose exec api python -m app.create_admin` and enter a new email and password in the terminal. There is no default platform administrator. Use a separate browser tab for Admin → Platform. Keep the rider demo running in the first tab. The map refreshes every 1.5 seconds and shows all active orders and online riders. Pick an order in the dropdown to isolate it. Red bikes hold slots, green bikes are available, blue homes mark destinations and black shops mark pickups. The red road line shrinks to zero as the bike approaches on the Kolkata demo route. Use Previous and Next under Order history to browse all orders, 50 at a time. Completed and cancelled orders appear only in history. The latest 100 support checks appear alongside. Credentials for Grafana are separate.
6. **Customer → Orders** · Review the timeline or start another order. One active order at a time keeps the demo's simulated rider and GPS path consistent. Avoid running competing rider simulations in this zone.

![Tracking](screenshots/trip.png)

## Routing and monitoring

The kitchen and drop-off are synthetic stops on a fixed Kolkata route generated using [OSRM](https://project-osrm.org/) with [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), whose data is available under the ODbL. `simulator/kolkata.json` stores longitude and latitude pairs. The first point varies along the first road segment. `simulator/route.py` samples equal distances for 40 seconds of accelerated travel and projects matching fixes onto the geometry. ETA is calculated at the configured travel speed. It is not a countdown of the accelerated demo. Other destinations or fixes more than five metres off this route use Haversine distance. No traffic or real-time rerouting is provided. Leaflet street tiles need internet. The route does not require a routing request at runtime.

Grafana’s first two panels count orders placed and completed over a rolling five minutes across sessions. Other panels distinguish cumulative orders, online slots held by offers and assignments, assigned slots across all riders, payment states, P95 dispatch and API latency, and support responses by source. API counters reset on process restart. GPS pings and SSE use real backend endpoints.

The web container serves React through Nginx. Its /api requests pass through the loopback demo service to FastAPI. The demo service signs test webhooks and streams the customer feed. No payment key is shipped to the browser. The demo service keeps pending payment IDs in memory. If you restart it before paying, cancel the old order and place another.

## Development and verification

For hot reload, stop just the frontend container and use `npm ci` and `npm run dev` inside frontend. For isolated browser tests, run npm ci in frontend, then run .\check-frontend.ps1 from the project root. This uses the tomato-check Compose project with separate data volumes. Direct npm test targets port 5173 and adds synthetic orders to the regular database. Tests use Edge on Windows or Playwright Chromium on Linux. They create synthetic records. The original single-page demo remains at [port 8080](http://127.0.0.1:8080/).

```powershell
docker compose --profile frontend --profile monitoring stop
```

The role switcher and mock checkout are for isolated local demonstrations. Keep the frontend and demo profiles disabled on public deployments.



## Separating orders

Admin → Platform opens on Storefront. Choose Tests & simulations to view the other records. Grafana has an Order source selector with the same default. Summary cards, recent orders, active delivery markers, rider availability and customer support checks follow that selection. The rolling five-minute counters can be zero even when the all-time total is positive.

Nginx labels the port 5173 checkout path. The demo client forwards this label to the API when synthetic actors are created. Orders inherit the customer’s channel. Dispatch matches riders within that channel. Included Playwright tests send X-Automation and the isolated test Compose project has its own database and ports. API calls from the simulator, the port 8080 demo, unaffiliated registered users and unclassified older records use the sandbox by default. This reporting label is not an access control. Admin authentication is required in either view.

Migration 002 retains all records. Existing orders default to sandbox, and only confirmed historical storefront orders and their associated accounts should be reclassified by an operator. Previously combined Prometheus samples do not have a channel label, so split graphs start at rollout. The dashboard uses pending outbox events for each channel because RabbitMQ queue depth is shared by the whole deployment.

## Photo credit

The homepage uses [Zoshua Colah’s food photograph](https://unsplash.com/photos/dal-makhani-with-rice-and-flatbread-YNMLJcE9sdk) under the [Unsplash License](https://unsplash.com/license). The restaurant and individual dish pictures are illustrative.
