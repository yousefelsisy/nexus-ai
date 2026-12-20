"""Phase 7 upgrade tests: departments, org chart, boards, hiring, actions, chat."""
import itertools
import json

_counter = itertools.count(1)


def _user(client, tag):
    n = next(_counter)
    email = f"upgrade_{tag}_{n}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    r = client.post("/auth/login", data={"username": email, "password": "password123"})
    return r.json()["access_token"], email


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _company(client, token, name="Upgrade Co"):
    r = client.post("/companies", json={"name": name}, headers=_h(token))
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _provider(client, token, name="Test Provider"):
    r = client.post("/providers", json={"name": name, "base_url": "http://localhost:8080"}, headers=_h(token))
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _employee(client, token, company_id, name="Test Emp", role="Assistant", provider_id=None, model="gpt-4", **kwargs):
    payload = {"name": name, "role": role}
    if provider_id:
        payload["provider_connection_id"] = provider_id
        payload["provider_model_id"] = model
    payload.update(kwargs)
    r = client.post(f"/employees?company_id={company_id}", json=payload, headers=_h(token))
    assert r.status_code in (200, 201), r.text
    return r.json()


def _dept(client, token, company_id, name="Engineering", **kwargs):
    payload = {"name": name}
    payload.update(kwargs)
    r = client.post(f"/org/departments?company_id={company_id}", json=payload, headers=_h(token))
    assert r.status_code in (200, 201), r.text
    return r.json()


def _hiring(client, token, company_id, title="Need dev", role="Developer", dept_id=None):
    payload = {"title": title, "role_needed": role}
    if dept_id:
        payload["department_id"] = dept_id
    r = client.post(f"/hiring/requests?company_id={company_id}", json=payload, headers=_h(token))
    assert r.status_code in (200, 201), r.text
    return r.json()


class TestUpgrade:
    # --- Departments CRUD + AuthZ ---
    def test_departments_crud_and_authz(self, client):
        owner, _ = _user(client, "dept_owner")
        cid = _company(client, owner)

        # Owner can create
        dept = _dept(client, owner, cid, "Engineering", color="#1f77b4")
        did = dept["id"]
        assert dept["name"] == "Engineering"
        assert dept["color"] == "#1f77b4"

        # Owner can list
        lst = client.get(f"/org/departments?company_id={cid}", headers=_h(owner)).json()
        assert len(lst) == 1
        assert lst[0]["id"] == did

        # Owner can get
        got = client.get(f"/org/departments/{did}?company_id={cid}", headers=_h(owner)).json()
        assert got["id"] == did

        # Owner can update
        upd = client.patch(f"/org/departments/{did}?company_id={cid}", json={"name": "Eng", "color": "#ff7f0e"}, headers=_h(owner)).json()
        assert upd["name"] == "Eng"
        assert upd["color"] == "#ff7f0e"

        # Viewer cannot mutate
        viewer, _ = _user(client, "dept_viewer")
        # Need to join viewer to company
        from tests.test_collab import _invite, _join
        code = _invite(client, owner, cid, "viewer")
        _join(client, viewer, code)
        assert client.post(f"/org/departments?company_id={cid}", json={"name": "X"}, headers=_h(viewer)).status_code == 403
        assert client.patch(f"/org/departments/{did}?company_id={cid}", json={"name": "Y"}, headers=_h(viewer)).status_code == 403
        assert client.delete(f"/org/departments/{did}?company_id={cid}", headers=_h(viewer)).status_code == 403

        # Owner can delete
        assert client.delete(f"/org/departments/{did}?company_id={cid}", headers=_h(owner)).status_code == 200

    # --- Employee dept/rank/manager cycle detection ---
    def test_employee_dept_rank_manager_cycle_422(self, client):
        owner, _ = _user(client, "cycle_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        # Create CEO
        ceo = _employee(client, owner, cid, "CEO", "Chief Executive", prov, rank="ceo")
        ceo_id = ceo["id"]

        # Create dept
        dept = _dept(client, owner, cid, "Engineering")
        dept_id = dept["id"]

        # Create manager under CEO
        mgr = _employee(client, owner, cid, "Manager", "Engineering Manager", prov, rank="team_lead", department_id=dept_id, manager_id=ceo_id)
        mgr_id = mgr["id"]

        # Create member under manager
        mem = _employee(client, owner, cid, "Member", "Developer", prov, rank="member", department_id=dept_id, manager_id=mgr_id)
        mem_id = mem["id"]

        # Attempt to create cycle: set manager's manager to member -> 422
        r = client.patch(f"/employees/{mgr_id}?company_id={cid}", json={"manager_id": mem_id}, headers=_h(owner))
        assert r.status_code == 422, r.text
        assert "cycle" in r.text.lower()

        # Attempt to create self-cycle
        r = client.patch(f"/employees/{mem_id}?company_id={cid}", json={"manager_id": mem_id}, headers=_h(owner))
        assert r.status_code == 422, r.text

        # Valid manager change works
        r = client.patch(f"/employees/{mem_id}?company_id={cid}", json={"manager_id": ceo_id}, headers=_h(owner))
        assert r.status_code == 200, r.text

    # --- Org Chart ---
    def test_org_chart(self, client):
        owner, _ = _user(client, "org_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        # Create CEO first
        ceo = _employee(client, owner, cid, "Alice CEO", "Chief Executive", prov, rank="ceo")
        ceo_id = ceo["id"]

        # Create dept with CEO as head
        dept = _dept(client, owner, cid, "Engineering", color="#1f77b4", head_employee_id=ceo_id)
        dept_id = dept["id"]

        # Update CEO with department
        client.patch(f"/employees/{ceo_id}?company_id={cid}", json={"department_id": dept_id}, headers=_h(owner))

        # Create dept head
        head = _employee(client, owner, cid, "Bob Head", "Engineering Head", prov, rank="department_head", department_id=dept_id, manager_id=ceo_id)
        head_id = head["id"]

        # Update dept with head
        client.patch(f"/org/departments/{dept_id}?company_id={cid}", json={"head_employee_id": head_id}, headers=_h(owner))

        # Create team lead
        lead = _employee(client, owner, cid, "Carol Lead", "Team Lead", prov, rank="team_lead", department_id=dept_id, manager_id=head_id)
        lead_id = lead["id"]

        # Create member
        mem = _employee(client, owner, cid, "Dave Member", "Developer", prov, rank="member", department_id=dept_id, manager_id=lead_id)

        # Get org chart
        chart = client.get(f"/org/companies/{cid}/org-chart", headers=_h(owner)).json()
        assert chart["company_id"] == cid
        assert len(chart["departments"]) == 1
        assert chart["departments"][0]["id"] == dept_id

        # Tree should have CEO at root
        tree = chart["tree"]
        assert len(tree) == 1
        root = tree[0]
        assert root["id"] == ceo_id
        assert root["rank"] == "ceo"
        assert root["is_department_head"] is False  # not dept head

        # CEO has head as child
        assert len(root["children"]) == 1
        child1 = root["children"][0]
        assert child1["id"] == head_id
        assert child1["rank"] == "department_head"
        assert child1["is_department_head"] is True

        # Head has lead as child
        assert len(child1["children"]) == 1
        child2 = child1["children"][0]
        assert child2["id"] == lead_id
        assert child2["rank"] == "team_lead"

        # Lead has member as child
        assert len(child2["children"]) == 1
        child3 = child2["children"][0]
        assert child3["rank"] == "member"

    # --- Task Board: grouping + manual card ---
    def test_task_board_grouping_and_manual_card(self, client):
        owner, _ = _user(client, "board_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        emp = _employee(client, owner, cid, "Worker", "Developer", prov)
        emp_id = emp["id"]

        # Create tasks - they'll be in queued status (mapped to "planned")
        r1 = client.post(f"/tasks?company_id={cid}", json={"title": "Task 1", "prompt": "do it", "employee_id": emp_id}, headers=_h(owner))
        task1_id = r1.json()["id"]
        r2 = client.post(f"/tasks?company_id={cid}", json={"title": "Task 2", "prompt": "do it", "employee_id": emp_id}, headers=_h(owner))
        task2_id = r2.json()["id"]

        # Update one to running and one to completed using the task router
        from app.models.task import TaskStatus
        client.patch(f"/tasks/{task1_id}?company_id={cid}", json={"status": TaskStatus.RUNNING.value}, headers=_h(owner))
        client.patch(f"/tasks/{task2_id}?company_id={cid}", json={"status": TaskStatus.CANCELLED.value}, headers=_h(owner))

        # Get task board
        board = client.get(f"/boards/{cid}/tasks", headers=_h(owner)).json()
        assert "columns" in board
        col_map = {c["column"]: c for c in board["columns"]}

        # Check tasks grouped by column (2 planned, 1 in_progress, 1 done)
        # Actually, tasks start as queued (planned), then we changed one to running (in_progress), one to completed (done)
        # But there are only 2 tasks created, so we get 1 planned (if there's another task) or 0 planned
        # Let's create another task that stays in planned
        r3 = client.post(f"/tasks?company_id={cid}", json={"title": "Task 3", "prompt": "do it", "employee_id": emp_id}, headers=_h(owner))

        board = client.get(f"/boards/{cid}/tasks", headers=_h(owner)).json()
        col_map = {c["column"]: c for c in board["columns"]}
        assert len(col_map["planned"]["cards"]) >= 1
        assert len(col_map["in_progress"]["cards"]) >= 1
        assert len(col_map["done"]["cards"]) >= 1

        # Create manual card
        card = client.post(f"/boards/{cid}/cards", json={"board": "tasks", "column": "in_progress", "title": "Manual Card", "body": "Notes"}, headers=_h(owner)).json()
        assert card["board"] == "tasks"
        assert card["column"] == "in_progress"
        assert card["task_id"] is None
        assert card["memory_id"] is None

        # Manual card appears on board
        board2 = client.get(f"/boards/{cid}/tasks", headers=_h(owner)).json()
        col_map2 = {c["column"]: c for c in board2["columns"]}
        assert len(col_map2["in_progress"]["cards"]) >= 2  # at least 1 task + 1 manual
        manual_cards = [c for c in col_map2["in_progress"]["cards"] if c["task_id"] is None]
        assert len(manual_cards) == 1

        # Update manual card
        card_id = card["id"]
        upd = client.patch(f"/boards/{cid}/cards/{card_id}", json={"column": "done", "title": "Updated Manual"}, headers=_h(owner)).json()
        assert upd["column"] == "done"
        assert upd["title"] == "Updated Manual"

        # Delete manual card
        assert client.delete(f"/boards/{cid}/cards/{card_id}", headers=_h(owner)).status_code == 200

    # --- Memory Board: scope filter ---
    def test_memory_board_scope_filter(self, client):
        owner, _ = _user(client, "mem_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        # Create two employees with different memory_scopes
        emp1 = _employee(client, owner, cid, "Emp1", "Analyst", prov, memory_scopes=["company", "employee", "task"])
        emp1_id = emp1["id"]
        emp2 = _employee(client, owner, cid, "Emp2", "Analyst", prov, memory_scopes=["company", "task"])  # no employee scope
        emp2_id = emp2["id"]

        task = client.post(f"/tasks?company_id={cid}", json={"employee_id": emp1_id, "title": "T", "prompt": "p"}, headers=_h(owner)).json()
        # Create some memories
        from app.models.memory import MemoryScope
        mem_scopes = [
            (MemoryScope.COMPANY.value, None, None),  # company scope
            (MemoryScope.EMPLOYEE.value, emp1_id, None),  # emp1 employee scope
            (MemoryScope.EMPLOYEE.value, emp2_id, None),  # emp2 employee scope
            (MemoryScope.TASK.value, None, task["id"]),  # task scope
        ]
        for scope, emp_id, task_id in mem_scopes:
            payload = {"title": f"Mem {scope}", "content": "content", "scope": scope, "company_id": cid}
            if emp_id:
                payload["employee_id"] = emp_id
            if task_id:
                payload["task_id"] = task_id
            client.post("/memory", json=payload, headers=_h(owner))

        # Get memory board WITHOUT employee filter -> all company memories
        board = client.get(f"/boards/{cid}/memory", headers=_h(owner)).json()
        company_mems = [c for c in board if c["column"] == "company"]
        assert len(company_mems) >= 1

        # Get memory board WITH emp1 filter -> should see company + emp1 employee + task
        board1 = client.get(f"/boards/{cid}/memory?employee_id={emp1_id}", headers=_h(owner)).json()
        cols1 = {c["column"] for c in board1}
        assert "company" in cols1
        assert "employee" in cols1  # emp1's employee scope
        assert "task" in cols1
        # Should NOT see emp2's employee memories
        emp_mems = [c for c in board1 if c["column"] == "employee"]
        emp_mem_employee_ids = {c.get("employee_id") for c in emp_mems}
        assert emp1_id in emp_mem_employee_ids
        assert emp2_id not in emp_mem_employee_ids

        # Get memory board WITH emp2 filter -> should see company + emp2 employee + task
        board2 = client.get(f"/boards/{cid}/memory?employee_id={emp2_id}", headers=_h(owner)).json()
        emp_mems2 = [c for c in board2 if c["column"] == "employee"]
        emp_mem_employee_ids2 = {c.get("employee_id") for c in emp_mems2}
        assert emp2_id in emp_mem_employee_ids2
        assert emp1_id not in emp_mem_employee_ids2

    # --- Hiring Request: propose + approve creates employee ---
    def test_hiring_request_propose_approve_creates_employee(self, client):
        owner, _ = _user(client, "hire_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        # Create dept
        dept = _dept(client, owner, cid, "Engineering")
        dept_id = dept["id"]

        # Create hiring request
        hr = _hiring(client, owner, cid, "Need Developer", "Developer", dept_id)
        hr_id = hr["id"]
        assert hr["status"] == "open"

        # Propose (deterministic)
        prop = client.post(f"/hiring/requests/{hr_id}/propose?company_id={cid}", headers=_h(owner)).json()
        assert prop["status"] == "proposed"
        assert prop["proposed_name"] is not None
        assert prop["proposed_system_prompt"] is not None
        assert prop["proposed_rank"] is not None

        # Approve (admin+) -> creates employee
        appr = client.post(f"/hiring/requests/{hr_id}/approve?company_id={cid}", headers=_h(owner)).json()
        assert appr["status"] == "hired"
        assert appr["approved_employee_id"] is not None

        # Verify employee exists
        emp_id = appr["approved_employee_id"]
        emp = client.get(f"/employees/{emp_id}?company_id={cid}", headers=_h(owner)).json()
        assert emp["id"] == emp_id
        assert emp["role"] == "Developer"
        assert emp["department_id"] == dept_id
        assert emp["name"] == prop["proposed_name"]

    # --- Agent Action: permitted executes (create_department with flag) ---
    def test_agent_action_permitted_executes(self, client):
        owner, _ = _user(client, "action_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        # Create employee with action_permissions allowing create_department
        emp = _employee(client, owner, cid, "Agent", "Automation", prov,
                       action_permissions={"can_create_department": True})
        emp_id = emp["id"]

        # Actor needs to be an employee in the company
        actor = _employee(client, owner, cid, "Actor", "Manager", prov,
                          action_permissions={"can_create_department": True}, rank="team_lead")
        actor_id = actor["id"]

        # Execute action as owner (who owns actor employee)
        action = client.post(f"/actions?company_id={cid}", json={
            "employee_id": emp_id,  # employee being acted upon (not used for create_department)
            "action": "create_department",
            "payload": {"dept_data": {"name": "Auto Dept", "color": "#2ca02c"}}
        }, headers=_h(owner)).json()

        assert action["success"] is True
        assert action["proposal_id"] is None
        assert "Auto Dept" in action["message"]

        # Verify department was created
        depts = client.get(f"/org/departments?company_id={cid}", headers=_h(owner)).json()
        auto_depts = [d for d in depts if d["name"] == "Auto Dept"]
        assert len(auto_depts) == 1

    # --- Agent Action: unpermitted creates proposal -> manager -> CEO -> owner approves -> executes ---
    def test_agent_action_unpermitted_proposal_chain(self, client):
        owner, _ = _user(client, "chain_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        # Create CEO
        ceo = _employee(client, owner, cid, "CEO", "Chief", prov, rank="ceo")
        ceo_id = ceo["id"]

        # Create manager under CEO
        mgr = _employee(client, owner, cid, "Manager", "Mgr", prov, rank="team_lead", manager_id=ceo_id)
        mgr_id = mgr["id"]

        # Create actor under manager (no create_department permission)
        actor = _employee(client, owner, cid, "Actor", "Worker", prov, rank="member", manager_id=mgr_id)
        actor_id = actor["id"]

        # Actor tries to create department (no permission) -> should create proposal
        action = client.post(f"/actions?company_id={cid}", json={
            "employee_id": actor_id,
            "action": "create_department",
            "payload": {"dept_data": {"name": "Proposed Dept"}}
        }, headers=_h(owner)).json()

        assert action["success"] is False
        assert action["proposal_id"] is not None
        pid = action["proposal_id"]
        assert "awaiting" in action["message"].lower()

        # Proposal should be pending with manager as reviewer
        props = client.get(f"/actions/proposals?company_id={cid}", headers=_h(owner)).json()
        prop = next(p for p in props if p["id"] == pid)
        assert prop["status"] == "pending"
        assert prop["current_reviewer_employee_id"] == mgr_id

        # Manager forwards to CEO
        decide = client.post(f"/actions/proposals/{pid}/decide?company_id={cid}", json={
            "decision": "forward",
            "note": "forwarding up"
        }, headers=_h(owner)).json()
        assert decide["status"] == "pending"
        assert decide["current_reviewer_employee_id"] == ceo_id

        # CEO forwards to owner (no more managers)
        # Need to check what happens when CEO forwards
        # The owner (user) can decide
        # Owner approves
        decide2 = client.post(f"/actions/proposals/{pid}/decide?company_id={cid}", json={
            "decision": "approve"
        }, headers=_h(owner)).json()
        assert decide2["status"] == "executed"
        assert decide2["result"] is not None

        # Verify department was created
        depts = client.get(f"/org/departments?company_id={cid}", headers=_h(owner)).json()
        prop_depts = [d for d in depts if d["name"] == "Proposed Dept"]
        assert len(prop_depts) == 1

    # --- Chat: thread persists messages (no provider -> honest note) ---
    def test_chat_thread_persists_messages_no_provider_honest_note(self, client):
        owner, _ = _user(client, "chat_owner")
        cid = _company(client, owner)

        # Create employee WITHOUT provider
        emp = _employee(client, owner, cid, "Bot", "Assistant", provider_id=None)
        emp_id = emp["id"]

        # Get/create thread
        thread = client.get(f"/chat/threads/{emp_id}?company_id={cid}", headers=_h(owner)).json()
        tid = thread["id"]
        assert thread["employee_id"] == emp_id

        # Post message
        msg = client.post(f"/chat/threads/{tid}/messages?company_id={cid}", json={"content": "Hello"}, headers=_h(owner)).json()
        assert msg["role"] == "system"
        assert "no provider" in msg["content"].lower() or "provider" in msg["content"].lower()

        # Thread persists messages
        thread2 = client.get(f"/chat/threads/{tid}?company_id={cid}", headers=_h(owner)).json()
        assert len(thread2["messages"]) >= 2  # user + system
        roles = [m["role"] for m in thread2["messages"]]
        assert "user" in roles
        assert "system" in roles

    # --- action_permissions exposed on employee ---
    def test_action_permissions_exposed(self, client):
        owner, _ = _user(client, "perm_owner")
        cid = _company(client, owner)
        prov = _provider(client, owner)

        perms = {"can_create_department": True, "can_hire": False, "can_fire": True, "can_edit_office": True, "can_manage_tasks": False}
        emp = _employee(client, owner, cid, "PermBot", "Tester", prov, action_permissions=perms)
        emp_id = emp["id"]

        # Get employee - should expose action_permissions
        got = client.get(f"/employees/{emp_id}?company_id={cid}", headers=_h(owner)).json()
        assert "action_permissions" in got
        assert got["action_permissions"]["can_create_department"] is True
        assert got["action_permissions"]["can_hire"] is False
        assert got["action_permissions"]["can_fire"] is True
        assert got["action_permissions"]["can_edit_office"] is True
        assert got["action_permissions"]["can_manage_tasks"] is False

        # List employees also exposes it
        lst = client.get(f"/employees?company_id={cid}", headers=_h(owner)).json()
        found = next(e for e in lst if e["id"] == emp_id)
        assert found["action_permissions"]["can_create_department"] is True