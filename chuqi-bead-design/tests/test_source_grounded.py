"""初柒：实际错格的最小复现——原图全金，不能因为修补清单改为红。"""
from pathlib import Path
import copy,json,sys,tempfile,unittest
from PIL import Image,ImageDraw

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'modules'))
from source_grounded import empty_mask,voted_matrix,unsupported_cells,preserve_source_feature
from render_construction import render_construction,verify_construction
from image_to_bead_matrix import build_matrix,export,render_pattern_preview,matrix_fingerprint
from verify_delivery import verify,sha


class SourceGrounded(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name);self.source=self.dir/'source.png';self.db=self.dir/'db.json'
        self.db.write_text(json.dumps({'records':[{'色号':'G','附件底色HEX':'#FFCC33'},{'色号':'R','附件底色HEX':'#CC0011'},{'色号':'W','附件底色HEX':'#FFFFFF'},{'色号':'B','附件底色HEX':'#111111'}]}),encoding='utf-8')
        Image.new('RGB',(16,16),'#FFCC33').save(self.source)

    def base(self):return voted_matrix(self.source,self.db,4,4,allowed_codes=['G','R','W','B'])

    def test_gold_source_does_not_grow_red_holes(self):
        matrix=self.base()
        self.assertTrue(all(c['code']=='G' for row in matrix for c in row))

    def test_manual_red_inside_gold_is_reported(self):
        base=self.base();changed=copy.deepcopy(base);changed[2][2]['code']='R'
        issue=unsupported_cells(changed,base)
        self.assertEqual((issue[0]['row'],issue[0]['col'],issue[0]['source_support']),(3,3,0))

    def test_main_entry_can_use_vote_without_manual_roles(self):
        actual=build_matrix(self.source,self.db,4,4,sampling='palette_vote')
        self.assertEqual(matrix_fingerprint(actual),matrix_fingerprint(self.base()))

    def test_area_vote_preserves_majority_instead_of_averaging_to_new_color(self):
        im=Image.new('RGB',(8,4),'#FFCC33');ImageDraw.Draw(im).rectangle((0,0,5,3),fill='#CC0011');im.save(self.source)
        matrix=voted_matrix(self.source,self.db,1,1,fit='stretch')
        self.assertEqual(matrix[0][0]['code'],'R')
        self.assertGreater(matrix[0][0]['source_support']['R'],.7)

    def test_border_white_keeps_enclosed_white_face(self):
        im=Image.new('RGBA',(12,12),'white');ImageDraw.Draw(im).rectangle((3,3,8,8),fill='#111111');ImageDraw.Draw(im).rectangle((4,4,7,7),fill='white')
        mask=empty_mask(im,{'mode':'border_nearwhite'})
        self.assertEqual(mask.getpixel((0,0)),255)
        self.assertEqual(mask.getpixel((5,5)),0)

    def test_all_white_policy_opens_cutout_holes(self):
        im=Image.new('RGBA',(12,12),'#CC0011');ImageDraw.Draw(im).rectangle((4,4,7,7),fill='white')
        mask=empty_mask(im,{'mode':'all_nearwhite'})
        self.assertEqual(mask.getpixel((5,5)),255)
        self.assertEqual(mask.getpixel((0,0)),0)

    def test_background_does_not_ignore_true_alpha(self):
        im=Image.new('RGBA',(4,4),(0,0,0,0))
        self.assertEqual(empty_mask(im,{'mode':'all_nearwhite'}).getpixel((1,1)),255)

    def test_wrong_white_seed_cannot_erase_gold(self):
        im=Image.new('RGBA',(8,8),'#FFCC33')
        with self.assertRaisesRegex(ValueError,'不在指定近白区域'):
            empty_mask(im,{'mode':'border_nearwhite','extra_white_seeds':[[4,4]]})

    def test_seed_only_removes_its_connected_white_component(self):
        im=Image.new('RGBA',(12,6),'#111111');ImageDraw.Draw(im).rectangle((1,1,4,4),fill='white');ImageDraw.Draw(im).rectangle((7,1,10,4),fill='white')
        mask=empty_mask(im,{'mode':'border_nearwhite','extra_white_seeds':[[2,2]]})
        self.assertEqual(mask.getpixel((2,2)),255)
        self.assertEqual(mask.getpixel((8,2)),0)

    def test_rendered_files_and_fake_pass_cannot_hide_source_unsupported_patch(self):
        baseline=self.base();changed=copy.deepcopy(baseline)
        changed[2][2].update(code='R',matched_hex='#CC0011')
        prov={'source_sha256':sha(self.source),'database_sha256':sha(self.db),'sampling':'palette_vote','fit':'contain','allowed_codes':['G','R','W','B'],'background':None,'quantization_colors':128}
        csvp,jsonp,_=export(changed,self.dir,provenance=prov)
        png=render_pattern_preview(changed,self.dir,scale=2)
        proof=self.dir/'proof.png';Image.new('RGB',(4,4),'white').save(proof)
        review=self.dir/'review.json'
        review.write_text(json.dumps({'source_sha256':sha(self.source),'final_matrix_sha256':matrix_fingerprint(changed),'pattern_sha256':sha(png),'source_original_confirmed':True,'reviewed_by':'synthetic_not_real_artwork','required_feature_ids':['text'],'features':[{'id':'text','status':'passed','source_observation':'合成色块','source_region':[0,0,16,16],'evidence':{'path':'proof.png','sha256':sha(proof)}}]}),encoding='utf-8')
        report=verify(jsonp,csvp,png,self.source,self.db,review)
        self.assertEqual(report['status'],'blocked')
        self.assertIn('没有足够原图颜色依据',report['errors'][0])

    def test_zero_support_feature_cannot_invent_a_red_line(self):
        base=self.base()
        fixed=preserve_source_feature(base,self.db,(16,16),{'name':'不存在的红线','source_region':[0,0,16,16],'codes':['R'],'min_support':.12})
        self.assertEqual(matrix_fingerprint(base),matrix_fingerprint(fixed))

    def test_real_thin_source_feature_projects_only_where_it_exists(self):
        im=Image.new('RGB',(16,16),'#FFCC33');ImageDraw.Draw(im).line((1,0,1,15),fill='#CC0011');im.save(self.source)
        base=self.base()
        fixed=preserve_source_feature(base,self.db,(16,16),{'name':'实际红线','source_region':[0,0,16,16],'codes':['R'],'min_support':.12})
        self.assertTrue(all(row[0]['code']=='R' for row in fixed))
        self.assertTrue(all(c['code']=='G' for row in fixed for c in row[1:]))
        self.assertFalse(unsupported_cells(fixed,base))

    def test_feature_cannot_override_cells_outside_declared_source_roi(self):
        im=Image.new('RGB',(16,16),'#FFCC33');ImageDraw.Draw(im).line((1,0,1,15),fill='#CC0011');im.save(self.source)
        base=self.base()
        fixed=preserve_source_feature(base,self.db,(16,16),{'name':'实际红线','source_region':[0,0,4,4],'codes':['R'],'min_support':.12})
        self.assertEqual(fixed[0][0]['code'],'R')
        self.assertTrue(all(fixed[y][0]['code']=='G' for y in range(1,4)))

    def test_saved_chart_labels_and_colors_are_checked(self):
        font=Path('C:/Windows/Fonts/msyh.ttc')
        if not font.exists():self.skipTest('system CJK font not available')
        matrix=self.base();target=self.dir/'chart.png'
        geometry=render_construction(matrix,target,font,'TEST','合成测试',cell=36)
        self.assertEqual(verify_construction(matrix,target,geometry,font)['checked_cells'],16)
        with Image.open(target) as raw:changed=raw.copy()
        changed.putpixel((geometry['left']+5,geometry['top']+5),(1,2,3));changed.save(target)
        with self.assertRaisesRegex(ValueError,'第1行第1列'):
            verify_construction(matrix,target,geometry,font)


if __name__=='__main__':unittest.main()
