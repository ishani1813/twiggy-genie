from app.agent import explicit_food_category, explicit_max_price


def test_specific_chaat_search_uses_only_the_requested_dish():
    assert explicit_food_category("show me papdi chaat") == "papdi\\s*chaat"
    assert explicit_food_category("I want aloo tikki chaat") == "aloo\\s*tikki\\s*chaat"


def test_broad_categories_remain_broad():
    assert explicit_food_category("show me chaat") == "chaat"
    assert explicit_food_category("something crunchy") == "crunchy"
    assert explicit_food_category("desserts please") == "dessert"


def test_explicit_budget_is_extracted():
    assert explicit_max_price("desserts under ₹200") == 200
    assert explicit_max_price("show snacks below 150") == 150
    assert explicit_max_price("something for ₹250") == 250


def test_no_budget_is_invented():
    assert explicit_max_price("show me some chaat") is None
