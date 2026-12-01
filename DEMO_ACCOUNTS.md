# Demo accounts

**These are made-up accounts and made-up data, created only to demonstrate how the app works.** No real people,
complaints or officers are involved. Every account's **password is the same as its username**
(e.g. username `bob`, password `bob`) — so anyone can try every role. Never use this setup for a real deployment.

The sign-in page also has one-tap buttons for the main demo accounts.

## Where to start

| Try this | Sign in as | What you'll see |
|---|---|---|
| A citizen's view | `lakshmi` (or `bob`, `imran`, `sunita`) | Feed with neighbours' posts, ~40 complaints in different states, officer replies in the inbox, an appeal decision, points and badges |
| A citizen who writes in Hindi | `imran` or `sunita` | Hindi interface, Hindi officer replies |
| An officer fixing complaints | `sunitha.lights` (streetlights), `ravi.roads` (roads), `farhan.water` (water) | Department inbox sorted by priority and deadline, messages sent to citizens, duplicate clusters |
| The supervisor | `supervisor` | Review queue with genuinely unclear complaints (e.g. "a burst pipe washed away the road" — Water or Roads?), decided appeals, escalations, a routing correction |
| The administrator | `admin` | City dashboards, department performance, the routing model and its corrections, audit-log verification |

## What the demo data contains

- **About 650 civic complaints** (roads, water, drains, garbage, street lights, power, traffic, health, schools,
  town planning) over the last 6 months across Hyderabad's wards, in English, Hindi and Hinglish, each with a full, verifiable history (registered → routed → assigned → in progress → resolved → confirmed),
  plus a heavier monsoon season.
- **11 issues near the place the demo video is recorded** (outside Hyderabad), so the "Issues near you" page has
  something to show at the presenter's location. They are not counted in the Hyderabad scorecard.
- **Officer work:** 70 replies to citizens (in English or Hindi, matching the complaint) and workload reassignments.
- **Supervisor work:** low-confidence complaints sent to the review queue and decided, a routing correction, appeals
  (one upheld and reopened, three dismissed), escalations of overdue complaints.
- **Stories to explore:** a live wire near a school (emergency), 32 people reporting the same pothole at Miyapur X Roads
  (one cluster), a contaminated-water spike in Charminar/Falaknuma, a suspicious streetlight "fix" that re-used the
  citizen's own photo, a Malakpet drain reopened three times.
- **Community feed:** 34 posts with likes, comments and notifications.

## Citizens

| Username = password | Name | Home area | Language | Complaints | Posts |
|---|---|---|---|---|---|
| `anil` | Anil Rao | Madhapur | English | 0 | 4 |
| `ayesha` | Ayesha Khan | Tolichowki | Hindi | 0 | 3 |
| `bob` | Bob Mathew | Kondapur | English | 39 | 2 |
| `divya` | Divya Varma | Ameerpet | English | 0 | 3 |
| `imran` | Imran Khan | Charminar | Hindi | 42 | 1 |
| `kiran` | Kiran Naidu | Miyapur | English | 0 | 4 |
| `lakshmi` | Lakshmi Devi | Kukatpally | English | 42 | 1 |
| `mahesh` | Mahesh Goud | Uppal | Hindi | 0 | 4 |
| `priya` | Priya Sharma | Gachibowli | English | 0 | 4 |
| `sameer` | Sameer Siddiqui | Malakpet | Hindi | 0 | 3 |
| `sunita` | Sunita Rao | LB Nagar | Hindi | 39 | 2 |
| `swathi` | Swathi Reddy | Kondapur | English | 0 | 3 |

## Supervisor and administrator

| Username = password | Name | What they do |
|---|---|---|
| `admin` | Commissioner's Office | Dashboards, analytics, audit-log check, routing model |
| `supervisor` | Deputy Commissioner | Review queue, routing decisions, appeals, escalations |

## Officers (one per department per zone)

| Username = password | Name | Department | Zones |
|---|---|---|---|
| `drainage.chr` | Venkat Patel | Sewerage & Drainage | Charminar |
| `drainage.khb` | Swathi Patel | Sewerage & Drainage | Khairatabad |
| `drainage.kkp` | Swathi Varma | Sewerage & Drainage | Kukatpally |
| `drainage.lbn` | Kiran Naidu | Sewerage & Drainage | LB Nagar |
| `drainage.sec` | Swathi Siddiqui | Sewerage & Drainage | Secunderabad |
| `drainage.slp` | Ayesha Chary | Sewerage & Drainage | Serilingampally |
| `education.chr` | Kiran Varma | Government Schools | Charminar |
| `education.khb` | Mahesh Chary | Government Schools | Khairatabad |
| `education.kkp` | Ayesha Siddiqui | Government Schools | Kukatpally |
| `education.lbn` | Kiran Siddiqui | Government Schools | LB Nagar |
| `education.sec` | Divya Naidu | Government Schools | Secunderabad |
| `education.slp` | Divya Varma | Government Schools | Serilingampally |
| `health.chr` | Venkat Chary | Public Health | Charminar |
| `health.khb` | Srinivas Varma | Public Health | Khairatabad |
| `health.kkp` | Nazia Goud | Public Health | Kukatpally |
| `health.lbn` | Venkat Varma | Public Health | LB Nagar |
| `health.sec` | Sameer Siddiqui | Public Health | Secunderabad |
| `health.slp` | Kiran Chary | Public Health | Serilingampally |
| `power.chr` | Mahesh Rao | Power Distribution | Charminar |
| `power.khb` | Venkat Goud | Power Distribution | Khairatabad |
| `power.kkp` | Swathi Naidu | Power Distribution | Kukatpally |
| `power.lbn` | Srinivas Patel | Power Distribution | LB Nagar |
| `power.sec` | Divya Varma | Power Distribution | Secunderabad |
| `power.slp` | Nazia Sharma | Power Distribution | Serilingampally |
| `ravi.roads` | Ravi Kumar | Roads & Municipal Engineering | Kukatpally, Serilingampally |
| `roads.chr` | Sameer Patel | Roads & Municipal Engineering | Charminar |
| `roads.khb` | Priya Siddiqui | Roads & Municipal Engineering | Khairatabad |
| `roads.lbn` | Ayesha Sharma | Roads & Municipal Engineering | LB Nagar |
| `roads.sec` | Venkat Goud | Roads & Municipal Engineering | Secunderabad |
| `sanitation.chr` | Divya Rao | Sanitation & Solid Waste | Charminar |
| `sanitation.khb` | Venkat Patel | Sanitation & Solid Waste | Khairatabad |
| `sanitation.kkp` | Ayesha Rao | Sanitation & Solid Waste | Kukatpally |
| `sanitation.lbn` | Nazia Varma | Sanitation & Solid Waste | LB Nagar |
| `sanitation.sec` | Priya Varma | Sanitation & Solid Waste | Secunderabad |
| `sanitation.slp` | Swathi Goud | Sanitation & Solid Waste | Serilingampally |
| `streetlights.chr` | Rahul Khan | Streetlights | Charminar |
| `streetlights.lbn` | Venkat Patel | Streetlights | LB Nagar |
| `streetlights.sec` | Kiran Chary | Streetlights | Secunderabad |
| `sunitha.lights` | Sunitha Reddy | Streetlights | Khairatabad, Kukatpally, Serilingampally |
| `town_planning.chr` | Mahesh Varma | Town Planning | Charminar |
| `town_planning.khb` | Srinivas Rao | Town Planning | Khairatabad |
| `town_planning.kkp` | Srinivas Goud | Town Planning | Kukatpally |
| `town_planning.lbn` | Ayesha Naidu | Town Planning | LB Nagar |
| `town_planning.sec` | Kiran Chary | Town Planning | Secunderabad |
| `town_planning.slp` | Rahul Varma | Town Planning | Serilingampally |
| `traffic.chr` | Nazia Sharma | Traffic & Road Safety | Charminar |
| `traffic.khb` | Divya Naidu | Traffic & Road Safety | Khairatabad |
| `traffic.kkp` | Anil Varma | Traffic & Road Safety | Kukatpally |
| `traffic.lbn` | Divya Patel | Traffic & Road Safety | LB Nagar |
| `traffic.sec` | Divya Chary | Traffic & Road Safety | Secunderabad |
| `traffic.slp` | Rahul Patel | Traffic & Road Safety | Serilingampally |
| `farhan.water` | Farhan Ali | Water Supply | Charminar |
| `water.khb` | Nazia Sharma | Water Supply | Khairatabad |
| `water.kkp` | Rahul Sharma | Water Supply | Kukatpally |
| `water.lbn` | Nazia Varma | Water Supply | LB Nagar |
| `water.sec` | Kiran Sharma | Water Supply | Secunderabad |
| `water.slp` | Divya Patel | Water Supply | Serilingampally |
