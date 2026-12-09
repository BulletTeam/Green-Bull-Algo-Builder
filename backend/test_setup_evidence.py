import json
from unittest import TestCase
from gb_backend.strategy.setup_scan import engine_module
from gb_backend.strategy.setup_evidence import known_slots,sample_conditions,slot_definition,slot_supported
from gb_backend.ai.scan_receipts import seal_page


class SetupOperandTests(TestCase):
    def test_exact_decimal_representation_survives_browser_json(self):
        engine=engine_module()
        slot=engine.slot("close","above","number",100.0,mul=1.0)
        definition=slot_definition(slot)
        self.assertEqual(definition["num"],"100.0")
        self.assertEqual(definition["mul"],"1.0")
        receipt=seal_page({"slots":[definition]})
        self.assertEqual(receipt,seal_page(json.loads(json.dumps(receipt))))

    def test_finite_operands_and_crossovers(self):
        engine=engine_module();np=engine.np
        sources={"close":np.array([99.,100.,101.,102.]),"orbh":np.array([np.nan,100.,100.,100.])}
        slot=engine.slot("close","cross_above","orbh")
        known,values=known_slots(engine,sources,[slot],4)
        self.assertEqual(known.tolist(),[False,False,True,True])
        self.assertEqual(sample_conditions(engine,sources,values,2,4),[{"slot_index":0,"left":"101.0","right":"100.0","state":"match"}])
        self.assertEqual(sample_conditions(engine,sources,values,0,4)[0]["state"],"unknown")
        slot["ls"]=376
        self.assertFalse(slot_supported(slot,set(sources)))

    def test_rising_uses_only_left_operand(self):
        engine=engine_module();np=engine.np
        sources={"close":np.array([99.,101.]),"orbh":np.array([np.nan,np.nan])}
        slot=engine.slot("close","rising","orbh")
        known,values=known_slots(engine,sources,[slot],2)
        self.assertEqual(known.tolist(),[False,True])
        self.assertEqual(sample_conditions(engine,sources,values,1,2)[0]["state"],"match")

    def test_condition_groups_are_preserved_in_scan_receipt(self):
        engine=engine_module()
        base=engine.slot('close','above','number',100.0)
        flat=[slot_definition(base),slot_definition(base)]
        grouped=[slot_definition(dict(base,group_open=1)),slot_definition(dict(base,group_close=1))]
        self.assertEqual([(v['group_open'],v['group_close']) for v in grouped],[(1,0),(0,1)])
        self.assertNotEqual(seal_page({'slots':flat})['evidence_sha256'],
                            seal_page({'slots':grouped})['evidence_sha256'])
        with self.assertRaises(ValueError):
            slot_definition(dict(base,group_open=True))
