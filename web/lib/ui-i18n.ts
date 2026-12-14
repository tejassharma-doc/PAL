'use client'

/**
 * Curated UI translations for the redesigned app.
 *
 * Keyed by the English source string, so wrapping is natural — t('Home') — and any
 * string that isn't wrapped, or isn't in a pack, simply falls back to English.
 * Covers the main Indian languages (hi, mr, gu, ta, te, bn, kn). Other languages
 * fall back to English until a pack is added. "PAL" is a product name — never keyed.
 *
 * Current language comes from localStorage `pal_preferred_lang` (set by Settings),
 * and the hook re-renders on the `storage` / `pal-uiprefs` events Settings fires.
 */
import { useCallback, useEffect, useState } from 'react'

type Pack = Record<string, string>

const hi: Pack = {
  'Home': 'होम', 'Ask': 'पूछें', 'Medicines': 'दवाइयाँ', 'Visits': 'विज़िट', 'Records': 'रिकॉर्ड', 'Family': 'परिवार', 'Settings': 'सेटिंग्स', 'Help': 'मदद', 'Notifications': 'सूचनाएँ',
  'doctor-anchored care': 'डॉक्टर-आधारित देखभाल', 'Viewing your record': 'आपका रिकॉर्ड देख रहे हैं',
  'Ask PAL': 'PAL से पूछें', 'Health records': 'स्वास्थ्य रिकॉर्ड', 'Profile': 'प्रोफ़ाइल', 'Reminders': 'रिमाइंडर',
  'Membership': 'सदस्यता', 'Reading': 'पढ़ना', 'Text size': 'टेक्स्ट आकार', 'Standard': 'मानक', 'Large': 'बड़ा', 'Largest': 'सबसे बड़ा',
  'High contrast': 'उच्च कंट्रास्ट', 'Read answers aloud': 'उत्तर ज़ोर से पढ़ें', 'Language': 'भाषा', 'Privacy': 'गोपनीयता', 'Account': 'खाता',
  'Sign out': 'साइन आउट', 'Mobile number': 'मोबाइल नंबर', 'Who can see my record': 'मेरा रिकॉर्ड कौन देख सकता है', 'Use my record without asking': 'बिना पूछे मेरा रिकॉर्ड उपयोग करें',
  'Help improve PAL': 'PAL को बेहतर बनाने में मदद करें', 'Download my data': 'मेरा डेटा डाउनलोड करें', 'Profile and emergency contact': 'प्रोफ़ाइल और आपातकालीन संपर्क',
  'Good morning': 'शुभ प्रभात', 'Good afternoon': 'शुभ दोपहर', 'Good evening': 'शुभ संध्या',
  'Needs your attention': 'आपके ध्यान की ज़रूरत', 'Latest readings': 'नवीनतम रीडिंग', 'Next visit': 'अगली विज़िट', 'See all': 'सभी देखें',
  'Add a report': 'रिपोर्ट जोड़ें', 'Take a photo': 'फ़ोटो लें', 'Choose a file': 'फ़ाइल चुनें', 'Open': 'खोलें',
  'Yes, I took it': 'हाँ, मैंने ले ली', 'In 10 minutes': '10 मिनट में', 'Skip this dose': 'यह खुराक छोड़ें',
  'Coming up': 'आगामी', 'Past visits': 'पिछली विज़िट', 'Answer pre-visit questions': 'विज़िट-पूर्व प्रश्नों के उत्तर दें',
  'Prescription': 'प्रिस्क्रिप्शन', 'What the doctor said': 'डॉक्टर ने क्या कहा', 'Care plan': 'देखभाल योजना',
  'Key readings': 'मुख्य रीडिंग', 'Reports and documents': 'रिपोर्ट और दस्तावेज़',
  'Ask about your health, in any language': 'अपनी सेहत के बारे में, किसी भी भाषा में पूछें', 'New question': 'नया प्रश्न', 'Past questions': 'पिछले प्रश्न', 'Thinking…': 'सोच रहे हैं…',
  'All your medicines': 'आपकी सभी दवाइयाँ', 'No upcoming visits.': 'कोई आगामी विज़िट नहीं।', 'Your family': 'आपका परिवार', 'Your groups': 'आपके समूह',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'कोई सक्रिय प्लान नहीं', 'Choose a plan to unlock PAL for you or your family.': 'अपने या अपने परिवार के लिए PAL अनलॉक करने हेतु एक प्लान चुनें।', 'Choose a plan': 'प्लान चुनें',
  'Family plan': 'फैमिली प्लान', 'Individual plan': 'व्यक्तिगत प्लान', 'PAL membership': 'PAL सदस्यता', 'Active': 'सक्रिय', 'Paused': 'रोका गया', 'Cancelled': 'रद्द किया गया',
  'Pause membership': 'सदस्यता रोकें', 'Cancel membership': 'सदस्यता रद्द करें', 'Resume membership': 'सदस्यता फिर शुरू करें', 'Renew membership': 'सदस्यता नवीनीकृत करें', 'Renews on': 'नवीनीकरण तिथि',
  'Makes every screen larger or smaller': 'हर स्क्रीन को बड़ा या छोटा करता है', 'Stronger colours and borders': 'गहरे रंग और किनारे', 'PAL speaks each answer automatically': 'PAL हर उत्तर अपने आप बोलकर सुनाता है',
  'Show all {n} languages': 'सभी {n} भाषाएँ दिखाएँ', 'Skip the permission question in Ask': 'पूछें में अनुमति का प्रश्न छोड़ें', 'Manage family access and consents': 'परिवार की पहुँच और सहमति प्रबंधित करें',
  'Share anonymous usage data': 'गुमनाम उपयोग डेटा साझा करें', 'A copy of everything PAL holds — coming soon': 'PAL के पास मौजूद सब कुछ की एक प्रति — जल्द आ रहा है',
  'Delete account': 'खाता हटाएँ', 'Permanently removes your account and all your data. This cannot be undone.': 'आपका खाता और सारा डेटा स्थायी रूप से हटा देता है। इसे वापस नहीं किया जा सकता।', 'Name, photo, blood group, ABHA ID': 'नाम, फ़ोटो, ब्लड ग्रुप, ABHA ID',
  'Sign out of PAL?': 'PAL से साइन आउट करें?', 'You can sign back in any time with your mobile number.': 'आप कभी भी अपने मोबाइल नंबर से फिर से साइन इन कर सकते हैं।', 'Stay signed in': 'साइन इन रहें',
  'Delete your account?': 'अपना खाता हटाएँ?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'यह आपकी प्रोफ़ाइल, रिकॉर्ड, दवाइयाँ, विज़िट, बातचीत और आपके खाते की हर चीज़ को स्थायी रूप से हटा देता है।', 'This cannot be undone.': 'इसे वापस नहीं किया जा सकता।',
  'Delete my account': 'मेरा खाता हटाएँ', 'Deleting…': 'हटाया जा रहा है…', 'Keep my account': 'मेरा खाता रखें', 'Could not delete your account': 'आपका खाता हटाया नहीं जा सका',
  // Records page — filters, headings, empty/loading/error states
  'All': 'सभी', 'Lab reports': 'लैब रिपोर्ट', 'Prescriptions': 'प्रिस्क्रिप्शन', 'Visit notes': 'विज़िट नोट्स', 'Added by you': 'आपके द्वारा जोड़े गए',
  'Reports, prescriptions and visit notes.': 'रिपोर्ट, प्रिस्क्रिप्शन और विज़िट नोट्स।', 'Loading…': 'लोड हो रहा है…', 'Check': 'जाँचें', "Couldn't load records": 'रिकॉर्ड लोड नहीं हो सके',
  'No records in this view yet. Add a report to get started.': 'इस दृश्य में अभी कोई रिकॉर्ड नहीं है। शुरू करने के लिए एक रिपोर्ट जोड़ें।', 'No readings yet. They appear here as reports are added.': 'अभी कोई रीडिंग नहीं। रिपोर्ट जुड़ने पर वे यहाँ दिखेंगी।', 'Tap any report to see the full result.': 'पूरा परिणाम देखने के लिए किसी भी रिपोर्ट पर टैप करें।',
}

const mr: Pack = {
  'Home': 'होम', 'Ask': 'विचारा', 'Medicines': 'औषधे', 'Visits': 'भेटी', 'Records': 'नोंदी', 'Family': 'कुटुंब', 'Settings': 'सेटिंग्ज', 'Help': 'मदत', 'Notifications': 'सूचना',
  'doctor-anchored care': 'डॉक्टर-आधारित काळजी', 'Viewing your record': 'तुमचा रेकॉर्ड पाहत आहात',
  'Ask PAL': 'PAL ला विचारा', 'Health records': 'आरोग्य नोंदी', 'Profile': 'प्रोफाइल', 'Reminders': 'स्मरणपत्रे',
  'Membership': 'सदस्यत्व', 'Reading': 'वाचन', 'Text size': 'मजकूर आकार', 'Standard': 'मानक', 'Large': 'मोठा', 'Largest': 'सर्वात मोठा',
  'High contrast': 'उच्च कॉन्ट्रास्ट', 'Read answers aloud': 'उत्तरे मोठ्याने वाचा', 'Language': 'भाषा', 'Privacy': 'गोपनीयता', 'Account': 'खाते',
  'Sign out': 'साइन आउट', 'Mobile number': 'मोबाइल नंबर', 'Who can see my record': 'माझा रेकॉर्ड कोण पाहू शकतो', 'Use my record without asking': 'न विचारता माझा रेकॉर्ड वापरा',
  'Help improve PAL': 'PAL सुधारण्यात मदत करा', 'Download my data': 'माझा डेटा डाउनलोड करा', 'Profile and emergency contact': 'प्रोफाइल व आणीबाणी संपर्क',
  'Good morning': 'शुभ सकाळ', 'Good afternoon': 'शुभ दुपार', 'Good evening': 'शुभ संध्याकाळ',
  'Needs your attention': 'तुमचे लक्ष हवे', 'Latest readings': 'अलीकडील रीडिंग', 'Next visit': 'पुढील भेट', 'See all': 'सर्व पाहा',
  'Add a report': 'अहवाल जोडा', 'Take a photo': 'फोटो काढा', 'Choose a file': 'फाइल निवडा', 'Open': 'उघडा',
  'Yes, I took it': 'होय, मी घेतली', 'In 10 minutes': '10 मिनिटांत', 'Skip this dose': 'ही मात्रा वगळा',
  'Coming up': 'आगामी', 'Past visits': 'मागील भेटी', 'Answer pre-visit questions': 'भेटीपूर्व प्रश्नांची उत्तरे द्या',
  'Prescription': 'प्रिस्क्रिप्शन', 'What the doctor said': 'डॉक्टर काय म्हणाले', 'Care plan': 'काळजी योजना',
  'Key readings': 'मुख्य रीडिंग', 'Reports and documents': 'अहवाल व कागदपत्रे',
  'Ask about your health, in any language': 'तुमच्या आरोग्याबद्दल, कोणत्याही भाषेत विचारा', 'New question': 'नवीन प्रश्न', 'Past questions': 'मागील प्रश्न', 'Thinking…': 'विचार करत आहे…',
  'All your medicines': 'तुमची सर्व औषधे', 'No upcoming visits.': 'आगामी भेटी नाहीत.', 'Your family': 'तुमचे कुटुंब', 'Your groups': 'तुमचे समूह',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'कोणताही सक्रिय प्लॅन नाही', 'Choose a plan to unlock PAL for you or your family.': 'तुमच्यासाठी किंवा कुटुंबासाठी PAL अनलॉक करण्यासाठी प्लॅन निवडा.', 'Choose a plan': 'प्लॅन निवडा',
  'Family plan': 'कुटुंब प्लॅन', 'Individual plan': 'वैयक्तिक प्लॅन', 'PAL membership': 'PAL सदस्यत्व', 'Active': 'सक्रिय', 'Paused': 'थांबवले', 'Cancelled': 'रद्द केले',
  'Pause membership': 'सदस्यत्व थांबवा', 'Cancel membership': 'सदस्यत्व रद्द करा', 'Resume membership': 'सदस्यत्व पुन्हा सुरू करा', 'Renew membership': 'सदस्यत्व नूतनीकरण करा', 'Renews on': 'नूतनीकरण तारीख',
  'Makes every screen larger or smaller': 'प्रत्येक स्क्रीन मोठी किंवा लहान करते', 'Stronger colours and borders': 'गडद रंग आणि किनारी', 'PAL speaks each answer automatically': 'PAL प्रत्येक उत्तर आपोआप बोलते',
  'Show all {n} languages': 'सर्व {n} भाषा दाखवा', 'Skip the permission question in Ask': 'विचारा मध्ये परवानगीचा प्रश्न वगळा', 'Manage family access and consents': 'कुटुंब प्रवेश आणि संमती व्यवस्थापित करा',
  'Share anonymous usage data': 'निनावी वापर डेटा शेअर करा', 'A copy of everything PAL holds — coming soon': 'PAL कडे असलेल्या सर्व गोष्टींची प्रत — लवकरच येत आहे',
  'Delete account': 'खाते हटवा', 'Permanently removes your account and all your data. This cannot be undone.': 'तुमचे खाते आणि सर्व डेटा कायमचा काढून टाकते. हे पूर्ववत करता येणार नाही.', 'Name, photo, blood group, ABHA ID': 'नाव, फोटो, रक्तगट, ABHA ID',
  'Sign out of PAL?': 'PAL मधून साइन आउट करायचे?', 'You can sign back in any time with your mobile number.': 'तुम्ही कधीही तुमच्या मोबाइल नंबरने पुन्हा साइन इन करू शकता.', 'Stay signed in': 'साइन इन राहा',
  'Delete your account?': 'तुमचे खाते हटवायचे?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'हे तुमची प्रोफाइल, नोंदी, औषधे, भेटी, संभाषणे आणि तुमच्या खात्यातील इतर सर्व काही कायमचे हटवते.', 'This cannot be undone.': 'हे पूर्ववत करता येणार नाही.',
  'Delete my account': 'माझे खाते हटवा', 'Deleting…': 'हटवत आहे…', 'Keep my account': 'माझे खाते ठेवा', 'Could not delete your account': 'तुमचे खाते हटवता आले नाही',
  // Records page — filters, headings, empty/loading/error states
  'All': 'सर्व', 'Lab reports': 'लॅब अहवाल', 'Prescriptions': 'प्रिस्क्रिप्शन', 'Visit notes': 'भेट नोंदी', 'Added by you': 'तुम्ही जोडलेले',
  'Reports, prescriptions and visit notes.': 'अहवाल, प्रिस्क्रिप्शन आणि भेट नोंदी.', 'Loading…': 'लोड होत आहे…', 'Check': 'तपासा', "Couldn't load records": 'नोंदी लोड करता आल्या नाहीत',
  'No records in this view yet. Add a report to get started.': 'या दृश्यात अजून कोणत्याही नोंदी नाहीत. सुरू करण्यासाठी अहवाल जोडा.', 'No readings yet. They appear here as reports are added.': 'अजून कोणतीही रीडिंग नाही. अहवाल जोडल्यावर ती येथे दिसतील.', 'Tap any report to see the full result.': 'संपूर्ण निकाल पाहण्यासाठी कोणत्याही अहवालावर टॅप करा.',
}

const gu: Pack = {
  'Home': 'હોમ', 'Ask': 'પૂછો', 'Medicines': 'દવાઓ', 'Visits': 'મુલાકાતો', 'Records': 'રેકોર્ડ્સ', 'Family': 'કુટુંબ', 'Settings': 'સેટિંગ્સ', 'Help': 'મદદ', 'Notifications': 'સૂચનાઓ',
  'doctor-anchored care': 'ડૉક્ટર-આધારિત સંભાળ', 'Viewing your record': 'તમારો રેકોર્ડ જોઈ રહ્યા છો',
  'Ask PAL': 'PAL ને પૂછો', 'Health records': 'આરોગ્ય રેકોર્ડ્સ', 'Profile': 'પ્રોફાઇલ', 'Reminders': 'રિમાઇન્ડર',
  'Membership': 'સભ્યપદ', 'Reading': 'વાંચન', 'Text size': 'ટેક્સ્ટ કદ', 'Standard': 'પ્રમાણભૂત', 'Large': 'મોટું', 'Largest': 'સૌથી મોટું',
  'High contrast': 'ઉચ્ચ કોન્ટ્રાસ્ટ', 'Read answers aloud': 'જવાબો મોટેથી વાંચો', 'Language': 'ભાષા', 'Privacy': 'ગોપનીયતા', 'Account': 'ખાતું',
  'Sign out': 'સાઇન આઉટ', 'Mobile number': 'મોબાઇલ નંબર', 'Who can see my record': 'મારો રેકોર્ડ કોણ જોઈ શકે', 'Use my record without asking': 'પૂછ્યા વિના મારો રેકોર્ડ વાપરો',
  'Help improve PAL': 'PAL સુધારવામાં મદદ કરો', 'Download my data': 'મારો ડેટા ડાઉનલોડ કરો', 'Profile and emergency contact': 'પ્રોફાઇલ અને કટોકટી સંપર્ક',
  'Good morning': 'શુભ સવાર', 'Good afternoon': 'શુભ બપોર', 'Good evening': 'શુભ સાંજ',
  'Needs your attention': 'તમારા ધ્યાનની જરૂર', 'Latest readings': 'તાજેતરના રીડિંગ', 'Next visit': 'આગલી મુલાકાત', 'See all': 'બધું જુઓ',
  'Add a report': 'રિપોર્ટ ઉમેરો', 'Take a photo': 'ફોટો લો', 'Choose a file': 'ફાઇલ પસંદ કરો', 'Open': 'ખોલો',
  'Yes, I took it': 'હા, મેં લીધી', 'In 10 minutes': '10 મિનિટમાં', 'Skip this dose': 'આ ડોઝ છોડો',
  'Coming up': 'આગામી', 'Past visits': 'ભૂતકાળની મુલાકાતો', 'Answer pre-visit questions': 'મુલાકાત પહેલાંના પ્રશ્નોના જવાબ આપો',
  'Prescription': 'પ્રિસ્ક્રિપ્શન', 'What the doctor said': 'ડૉક્ટરે શું કહ્યું', 'Care plan': 'સંભાળ યોજના',
  'Key readings': 'મુખ્ય રીડિંગ', 'Reports and documents': 'રિપોર્ટ અને દસ્તાવેજો',
  'Ask about your health, in any language': 'તમારા સ્વાસ્થ્ય વિશે, કોઈપણ ભાષામાં પૂછો', 'New question': 'નવો પ્રશ્ન', 'Past questions': 'ભૂતકાળના પ્રશ્નો', 'Thinking…': 'વિચારી રહ્યું છે…',
  'All your medicines': 'તમારી બધી દવાઓ', 'No upcoming visits.': 'કોઈ આગામી મુલાકાત નથી.', 'Your family': 'તમારું કુટુંબ', 'Your groups': 'તમારા જૂથો',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'કોઈ સક્રિય પ્લાન નથી', 'Choose a plan to unlock PAL for you or your family.': 'તમારા અથવા તમારા કુટુંબ માટે PAL અનલૉક કરવા પ્લાન પસંદ કરો.', 'Choose a plan': 'પ્લાન પસંદ કરો',
  'Family plan': 'કુટુંબ પ્લાન', 'Individual plan': 'વ્યક્તિગત પ્લાન', 'PAL membership': 'PAL સભ્યપદ', 'Active': 'સક્રિય', 'Paused': 'થોભાવ્યું', 'Cancelled': 'રદ કર્યું',
  'Pause membership': 'સભ્યપદ થોભાવો', 'Cancel membership': 'સભ્યપદ રદ કરો', 'Resume membership': 'સભ્યપદ ફરી શરૂ કરો', 'Renew membership': 'સભ્યપદ નવીકરણ કરો', 'Renews on': 'નવીકરણ તારીખ',
  'Makes every screen larger or smaller': 'દરેક સ્ક્રીન મોટી કે નાની કરે છે', 'Stronger colours and borders': 'ઘાટા રંગ અને કિનારીઓ', 'PAL speaks each answer automatically': 'PAL દરેક જવાબ આપમેળે બોલે છે',
  'Show all {n} languages': 'બધી {n} ભાષાઓ બતાવો', 'Skip the permission question in Ask': 'પૂછોમાં પરવાનગીનો પ્રશ્ન છોડો', 'Manage family access and consents': 'કુટુંબ ઍક્સેસ અને સંમતિઓ મેનેજ કરો',
  'Share anonymous usage data': 'અનામી વપરાશ ડેટા શેર કરો', 'A copy of everything PAL holds — coming soon': 'PAL પાસે રહેલી દરેક વસ્તુની નકલ — જલ્દી આવી રહ્યું છે',
  'Delete account': 'ખાતું કાઢી નાખો', 'Permanently removes your account and all your data. This cannot be undone.': 'તમારું ખાતું અને બધો ડેટા કાયમ માટે કાઢી નાખે છે. આ પાછું લઈ શકાતું નથી.', 'Name, photo, blood group, ABHA ID': 'નામ, ફોટો, બ્લડ ગ્રુપ, ABHA ID',
  'Sign out of PAL?': 'PAL માંથી સાઇન આઉટ કરવું?', 'You can sign back in any time with your mobile number.': 'તમે તમારા મોબાઇલ નંબરથી કોઈપણ સમયે ફરી સાઇન ઇન કરી શકો છો.', 'Stay signed in': 'સાઇન ઇન રહો',
  'Delete your account?': 'તમારું ખાતું કાઢી નાખવું?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'આ તમારી પ્રોફાઇલ, રેકોર્ડ્સ, દવાઓ, મુલાકાતો, વાતચીતો અને તમારા ખાતાની બીજી બધી વસ્તુઓ કાયમ માટે કાઢી નાખે છે.', 'This cannot be undone.': 'આ પાછું લઈ શકાતું નથી.',
  'Delete my account': 'મારું ખાતું કાઢી નાખો', 'Deleting…': 'કાઢી રહ્યું છે…', 'Keep my account': 'મારું ખાતું રાખો', 'Could not delete your account': 'તમારું ખાતું કાઢી શકાયું નથી',
  // Records page — filters, headings, empty/loading/error states
  'All': 'બધા', 'Lab reports': 'લૅબ રિપોર્ટ', 'Prescriptions': 'પ્રિસ્ક્રિપ્શન', 'Visit notes': 'મુલાકાત નોંધ', 'Added by you': 'તમે ઉમેરેલ',
  'Reports, prescriptions and visit notes.': 'રિપોર્ટ, પ્રિસ્ક્રિપ્શન અને મુલાકાત નોંધ.', 'Loading…': 'લોડ થઈ રહ્યું છે…', 'Check': 'તપાસો', "Couldn't load records": 'રેકોર્ડ લોડ થઈ શક્યા નથી',
  'No records in this view yet. Add a report to get started.': 'આ દૃશ્યમાં હજી કોઈ રેકોર્ડ નથી. શરૂ કરવા માટે રિપોર્ટ ઉમેરો.', 'No readings yet. They appear here as reports are added.': 'હજી કોઈ રીડિંગ નથી. રિપોર્ટ ઉમેરાતાં તે અહીં દેખાશે.', 'Tap any report to see the full result.': 'સંપૂર્ણ પરિણામ જોવા કોઈપણ રિપોર્ટ પર ટૅપ કરો.',
}

const ta: Pack = {
  'Home': 'முகப்பு', 'Ask': 'கேளுங்கள்', 'Medicines': 'மருந்துகள்', 'Visits': 'வருகைகள்', 'Records': 'பதிவுகள்', 'Family': 'குடும்பம்', 'Settings': 'அமைப்புகள்', 'Help': 'உதவி', 'Notifications': 'அறிவிப்புகள்',
  'doctor-anchored care': 'மருத்துவர் அடிப்படையிலான பராமரிப்பு', 'Viewing your record': 'உங்கள் பதிவைப் பார்க்கிறீர்கள்',
  'Ask PAL': 'PAL-ஐ கேளுங்கள்', 'Health records': 'சுகாதாரப் பதிவுகள்', 'Profile': 'சுயவிவரம்', 'Reminders': 'நினைவூட்டல்கள்',
  'Membership': 'உறுப்பினர்', 'Reading': 'வாசிப்பு', 'Text size': 'எழுத்து அளவு', 'Standard': 'நிலையான', 'Large': 'பெரியது', 'Largest': 'மிகப் பெரியது',
  'High contrast': 'அதிக மாறுபாடு', 'Read answers aloud': 'பதில்களை சத்தமாக படியுங்கள்', 'Language': 'மொழி', 'Privacy': 'தனியுரிமை', 'Account': 'கணக்கு',
  'Sign out': 'வெளியேறு', 'Mobile number': 'மொபைல் எண்', 'Who can see my record': 'என் பதிவை யார் பார்க்கலாம்', 'Use my record without asking': 'கேட்காமல் என் பதிவைப் பயன்படுத்து',
  'Help improve PAL': 'PAL-ஐ மேம்படுத்த உதவுங்கள்', 'Download my data': 'என் தரவைப் பதிவிறக்கு', 'Profile and emergency contact': 'சுயவிவரம் மற்றும் அவசர தொடர்பு',
  'Good morning': 'காலை வணக்கம்', 'Good afternoon': 'மதிய வணக்கம்', 'Good evening': 'மாலை வணக்கம்',
  'Needs your attention': 'உங்கள் கவனம் தேவை', 'Latest readings': 'சமீபத்திய அளவீடுகள்', 'Next visit': 'அடுத்த வருகை', 'See all': 'அனைத்தையும் பார்',
  'Add a report': 'அறிக்கையைச் சேர்', 'Take a photo': 'புகைப்படம் எடு', 'Choose a file': 'கோப்பைத் தேர்ந்தெடு', 'Open': 'திற',
  'Yes, I took it': 'ஆம், எடுத்துக்கொண்டேன்', 'In 10 minutes': '10 நிமிடத்தில்', 'Skip this dose': 'இந்த அளவைத் தவிர்',
  'Coming up': 'வரவிருக்கும்', 'Past visits': 'கடந்த வருகைகள்', 'Answer pre-visit questions': 'வருகைக்கு முந்தைய கேள்விகளுக்கு பதிலளி',
  'Prescription': 'மருந்துச்சீட்டு', 'What the doctor said': 'மருத்துவர் சொன்னது', 'Care plan': 'பராமரிப்பு திட்டம்',
  'Key readings': 'முக்கிய அளவீடுகள்', 'Reports and documents': 'அறிக்கைகள் மற்றும் ஆவணங்கள்',
  'Ask about your health, in any language': 'உங்கள் உடல்நலம் பற்றி, எந்த மொழியிலும் கேளுங்கள்', 'New question': 'புதிய கேள்வி', 'Past questions': 'கடந்த கேள்விகள்', 'Thinking…': 'யோசிக்கிறது…',
  'All your medicines': 'உங்கள் அனைத்து மருந்துகள்', 'No upcoming visits.': 'வரவிருக்கும் வருகைகள் இல்லை.', 'Your family': 'உங்கள் குடும்பம்', 'Your groups': 'உங்கள் குழுக்கள்',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'செயலில் உள்ள திட்டம் இல்லை', 'Choose a plan to unlock PAL for you or your family.': 'உங்களுக்கோ குடும்பத்திற்கோ PAL-ஐ திறக்க ஒரு திட்டத்தைத் தேர்ந்தெடுக்கவும்.', 'Choose a plan': 'திட்டத்தைத் தேர்ந்தெடுக்கவும்',
  'Family plan': 'குடும்ப திட்டம்', 'Individual plan': 'தனிநபர் திட்டம்', 'PAL membership': 'PAL உறுப்பினர்', 'Active': 'செயலில்', 'Paused': 'இடைநிறுத்தப்பட்டது', 'Cancelled': 'ரத்து செய்யப்பட்டது',
  'Pause membership': 'உறுப்பினரை இடைநிறுத்து', 'Cancel membership': 'உறுப்பினரை ரத்து செய்', 'Resume membership': 'உறுப்பினரை மீண்டும் தொடங்கு', 'Renew membership': 'உறுப்பினரை புதுப்பி', 'Renews on': 'புதுப்பிக்கும் தேதி',
  'Makes every screen larger or smaller': 'ஒவ்வொரு திரையையும் பெரிதாக்கும் அல்லது சிறிதாக்கும்', 'Stronger colours and borders': 'அடர் நிறங்களும் விளிம்புகளும்', 'PAL speaks each answer automatically': 'PAL ஒவ்வொரு பதிலையும் தானாக பேசும்',
  'Show all {n} languages': 'அனைத்து {n} மொழிகளையும் காட்டு', 'Skip the permission question in Ask': 'கேளுங்கள் இல் அனுமதி கேள்வியைத் தவிர்', 'Manage family access and consents': 'குடும்ப அணுகல் மற்றும் ஒப்புதல்களை நிர்வகி',
  'Share anonymous usage data': 'அநாமதேய பயன்பாட்டுத் தரவைப் பகிர்', 'A copy of everything PAL holds — coming soon': 'PAL வைத்திருக்கும் அனைத்தின் நகல் — விரைவில் வரும்',
  'Delete account': 'கணக்கை நீக்கு', 'Permanently removes your account and all your data. This cannot be undone.': 'உங்கள் கணக்கையும் அனைத்து தரவையும் நிரந்தரமாக நீக்குகிறது. இதை மாற்ற முடியாது.', 'Name, photo, blood group, ABHA ID': 'பெயர், புகைப்படம், இரத்தப் பிரிவு, ABHA ID',
  'Sign out of PAL?': 'PAL-இலிருந்து வெளியேறவா?', 'You can sign back in any time with your mobile number.': 'உங்கள் மொபைல் எண்ணுடன் எப்போது வேண்டுமானாலும் மீண்டும் உள்நுழையலாம்.', 'Stay signed in': 'உள்நுழைந்தே இரு',
  'Delete your account?': 'உங்கள் கணக்கை நீக்கவா?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'இது உங்கள் சுயவிவரம், பதிவுகள், மருந்துகள், வருகைகள், உரையாடல்கள் மற்றும் உங்கள் கணக்கில் உள்ள அனைத்தையும் நிரந்தரமாக நீக்குகிறது.', 'This cannot be undone.': 'இதை மாற்ற முடியாது.',
  'Delete my account': 'என் கணக்கை நீக்கு', 'Deleting…': 'நீக்குகிறது…', 'Keep my account': 'என் கணக்கை வைத்திரு', 'Could not delete your account': 'உங்கள் கணக்கை நீக்க முடியவில்லை',
  // Records page — filters, headings, empty/loading/error states
  'All': 'அனைத்தும்', 'Lab reports': 'ஆய்வக அறிக்கைகள்', 'Prescriptions': 'மருந்துச்சீட்டுகள்', 'Visit notes': 'வருகைக் குறிப்புகள்', 'Added by you': 'நீங்கள் சேர்த்தவை',
  'Reports, prescriptions and visit notes.': 'அறிக்கைகள், மருந்துச்சீட்டுகள் மற்றும் வருகைக் குறிப்புகள்.', 'Loading…': 'ஏற்றுகிறது…', 'Check': 'சரிபார்', "Couldn't load records": 'பதிவுகளை ஏற்ற முடியவில்லை',
  'No records in this view yet. Add a report to get started.': 'இந்தக் காட்சியில் இன்னும் பதிவுகள் இல்லை. தொடங்க ஒரு அறிக்கையைச் சேர்க்கவும்.', 'No readings yet. They appear here as reports are added.': 'இன்னும் அளவீடுகள் இல்லை. அறிக்கைகள் சேர்க்கப்படும்போது அவை இங்கே தோன்றும்.', 'Tap any report to see the full result.': 'முழு முடிவைக் காண ஏதேனும் அறிக்கையைத் தட்டவும்.',
}

const te: Pack = {
  'Home': 'హోమ్', 'Ask': 'అడగండి', 'Medicines': 'మందులు', 'Visits': 'సందర్శనలు', 'Records': 'రికార్డులు', 'Family': 'కుటుంబం', 'Settings': 'సెట్టింగ్‌లు', 'Help': 'సహాయం', 'Notifications': 'నోటిఫికేషన్లు',
  'doctor-anchored care': 'డాక్టర్-ఆధారిత సంరక్షణ', 'Viewing your record': 'మీ రికార్డును చూస్తున్నారు',
  'Ask PAL': 'PAL ని అడగండి', 'Health records': 'ఆరోగ్య రికార్డులు', 'Profile': 'ప్రొఫైల్', 'Reminders': 'రిమైండర్లు',
  'Membership': 'సభ్యత్వం', 'Reading': 'చదవడం', 'Text size': 'టెక్స్ట్ పరిమాణం', 'Standard': 'ప్రామాణిక', 'Large': 'పెద్దది', 'Largest': 'అతిపెద్దది',
  'High contrast': 'హై కాంట్రాస్ట్', 'Read answers aloud': 'సమాధానాలను గట్టిగా చదవండి', 'Language': 'భాష', 'Privacy': 'గోప్యత', 'Account': 'ఖాతా',
  'Sign out': 'సైన్ అవుట్', 'Mobile number': 'మొబైల్ నంబర్', 'Who can see my record': 'నా రికార్డును ఎవరు చూడగలరు', 'Use my record without asking': 'అడగకుండా నా రికార్డును వాడండి',
  'Help improve PAL': 'PAL ను మెరుగుపరచడంలో సహాయపడండి', 'Download my data': 'నా డేటాను డౌన్‌లోడ్ చేయండి', 'Profile and emergency contact': 'ప్రొఫైల్ మరియు అత్యవసర సంప్రదింపు',
  'Good morning': 'శుభోదయం', 'Good afternoon': 'శుభ మధ్యాహ్నం', 'Good evening': 'శుభ సాయంత్రం',
  'Needs your attention': 'మీ దృష్టి అవసరం', 'Latest readings': 'తాజా రీడింగ్‌లు', 'Next visit': 'తదుపరి సందర్శన', 'See all': 'అన్నీ చూడండి',
  'Add a report': 'నివేదికను జోడించండి', 'Take a photo': 'ఫోటో తీయండి', 'Choose a file': 'ఫైల్ ఎంచుకోండి', 'Open': 'తెరవండి',
  'Yes, I took it': 'అవును, తీసుకున్నాను', 'In 10 minutes': '10 నిమిషాల్లో', 'Skip this dose': 'ఈ డోస్ వదిలేయండి',
  'Coming up': 'రాబోయే', 'Past visits': 'గత సందర్శనలు', 'Answer pre-visit questions': 'సందర్శనకు ముందు ప్రశ్నలకు సమాధానం ఇవ్వండి',
  'Prescription': 'ప్రిస్క్రిప్షన్', 'What the doctor said': 'డాక్టర్ చెప్పినది', 'Care plan': 'సంరక్షణ ప్రణాళిక',
  'Key readings': 'ముఖ్య రీడింగ్‌లు', 'Reports and documents': 'నివేదికలు మరియు పత్రాలు',
  'Ask about your health, in any language': 'మీ ఆరోగ్యం గురించి, ఏ భాషలోనైనా అడగండి', 'New question': 'కొత్త ప్రశ్న', 'Past questions': 'గత ప్రశ్నలు', 'Thinking…': 'ఆలోచిస్తోంది…',
  'All your medicines': 'మీ అన్ని మందులు', 'No upcoming visits.': 'రాబోయే సందర్శనలు లేవు.', 'Your family': 'మీ కుటుంబం', 'Your groups': 'మీ గ్రూపులు',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'యాక్టివ్ ప్లాన్ లేదు', 'Choose a plan to unlock PAL for you or your family.': 'మీకు లేదా మీ కుటుంబానికి PAL అన్‌లాక్ చేయడానికి ప్లాన్ ఎంచుకోండి.', 'Choose a plan': 'ప్లాన్ ఎంచుకోండి',
  'Family plan': 'కుటుంబ ప్లాన్', 'Individual plan': 'వ్యక్తిగత ప్లాన్', 'PAL membership': 'PAL సభ్యత్వం', 'Active': 'యాక్టివ్', 'Paused': 'నిలిపివేయబడింది', 'Cancelled': 'రద్దు చేయబడింది',
  'Pause membership': 'సభ్యత్వాన్ని నిలిపివేయండి', 'Cancel membership': 'సభ్యత్వాన్ని రద్దు చేయండి', 'Resume membership': 'సభ్యత్వాన్ని తిరిగి ప్రారంభించండి', 'Renew membership': 'సభ్యత్వాన్ని పునరుద్ధరించండి', 'Renews on': 'పునరుద్ధరణ తేదీ',
  'Makes every screen larger or smaller': 'ప్రతి స్క్రీన్‌ను పెద్దదిగా లేదా చిన్నదిగా చేస్తుంది', 'Stronger colours and borders': 'గాఢ రంగులు మరియు అంచులు', 'PAL speaks each answer automatically': 'PAL ప్రతి సమాధానాన్ని స్వయంచాలకంగా చదువుతుంది',
  'Show all {n} languages': 'అన్ని {n} భాషలను చూపించు', 'Skip the permission question in Ask': 'అడగండిలో అనుమతి ప్రశ్నను దాటవేయి', 'Manage family access and consents': 'కుటుంబ యాక్సెస్ మరియు సమ్మతులను నిర్వహించండి',
  'Share anonymous usage data': 'అనామక వినియోగ డేటాను షేర్ చేయండి', 'A copy of everything PAL holds — coming soon': 'PAL వద్ద ఉన్న ప్రతిదాని కాపీ — త్వరలో వస్తోంది',
  'Delete account': 'ఖాతాను తొలగించండి', 'Permanently removes your account and all your data. This cannot be undone.': 'మీ ఖాతా మరియు మొత్తం డేటాను శాశ్వతంగా తొలగిస్తుంది. దీన్ని రద్దు చేయలేరు.', 'Name, photo, blood group, ABHA ID': 'పేరు, ఫోటో, బ్లడ్ గ్రూప్, ABHA ID',
  'Sign out of PAL?': 'PAL నుండి సైన్ అవుట్ చేయాలా?', 'You can sign back in any time with your mobile number.': 'మీరు మీ మొబైల్ నంబర్‌తో ఎప్పుడైనా తిరిగి సైన్ ఇన్ చేయవచ్చు.', 'Stay signed in': 'సైన్ ఇన్‌లో ఉండండి',
  'Delete your account?': 'మీ ఖాతాను తొలగించాలా?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'ఇది మీ ప్రొఫైల్, రికార్డులు, మందులు, సందర్శనలు, సంభాషణలు మరియు మీ ఖాతాలోని మిగతా అన్నింటినీ శాశ్వతంగా తొలగిస్తుంది.', 'This cannot be undone.': 'దీన్ని రద్దు చేయలేరు.',
  'Delete my account': 'నా ఖాతాను తొలగించండి', 'Deleting…': 'తొలగిస్తోంది…', 'Keep my account': 'నా ఖాతాను ఉంచండి', 'Could not delete your account': 'మీ ఖాతాను తొలగించలేకపోయాం',
  // Records page — filters, headings, empty/loading/error states
  'All': 'అన్నీ', 'Lab reports': 'ల్యాబ్ నివేదికలు', 'Prescriptions': 'ప్రిస్క్రిప్షన్లు', 'Visit notes': 'సందర్శన గమనికలు', 'Added by you': 'మీరు జోడించినవి',
  'Reports, prescriptions and visit notes.': 'నివేదికలు, ప్రిస్క్రిప్షన్లు మరియు సందర్శన గమనికలు.', 'Loading…': 'లోడ్ అవుతోంది…', 'Check': 'తనిఖీ చేయండి', "Couldn't load records": 'రికార్డులను లోడ్ చేయలేకపోయాం',
  'No records in this view yet. Add a report to get started.': 'ఈ వీక్షణలో ఇంకా రికార్డులు లేవు. ప్రారంభించడానికి ఒక నివేదికను జోడించండి.', 'No readings yet. They appear here as reports are added.': 'ఇంకా రీడింగ్‌లు లేవు. నివేదికలు జోడించినప్పుడు అవి ఇక్కడ కనిపిస్తాయి.', 'Tap any report to see the full result.': 'పూర్తి ఫలితాన్ని చూడటానికి ఏదైనా నివేదికపై నొక్కండి.',
}

const bn: Pack = {
  'Home': 'হোম', 'Ask': 'জিজ্ঞাসা', 'Medicines': 'ওষুধ', 'Visits': 'ভিজিট', 'Records': 'রেকর্ড', 'Family': 'পরিবার', 'Settings': 'সেটিংস', 'Help': 'সাহায্য', 'Notifications': 'বিজ্ঞপ্তি',
  'doctor-anchored care': 'ডাক্তার-ভিত্তিক যত্ন', 'Viewing your record': 'আপনার রেকর্ড দেখছেন',
  'Ask PAL': 'PAL কে জিজ্ঞাসা করুন', 'Health records': 'স্বাস্থ্য রেকর্ড', 'Profile': 'প্রোফাইল', 'Reminders': 'অনুস্মারক',
  'Membership': 'সদস্যপদ', 'Reading': 'পড়া', 'Text size': 'টেক্সট আকার', 'Standard': 'স্ট্যান্ডার্ড', 'Large': 'বড়', 'Largest': 'সবচেয়ে বড়',
  'High contrast': 'উচ্চ কনট্রাস্ট', 'Read answers aloud': 'উত্তর জোরে পড়ুন', 'Language': 'ভাষা', 'Privacy': 'গোপনীয়তা', 'Account': 'অ্যাকাউন্ট',
  'Sign out': 'সাইন আউট', 'Mobile number': 'মোবাইল নম্বর', 'Who can see my record': 'আমার রেকর্ড কে দেখতে পারে', 'Use my record without asking': 'না জিজ্ঞাসা করে আমার রেকর্ড ব্যবহার করুন',
  'Help improve PAL': 'PAL উন্নত করতে সাহায্য করুন', 'Download my data': 'আমার ডেটা ডাউনলোড করুন', 'Profile and emergency contact': 'প্রোফাইল ও জরুরি যোগাযোগ',
  'Good morning': 'শুভ সকাল', 'Good afternoon': 'শুভ অপরাহ্ন', 'Good evening': 'শুভ সন্ধ্যা',
  'Needs your attention': 'আপনার মনোযোগ প্রয়োজন', 'Latest readings': 'সর্বশেষ রিডিং', 'Next visit': 'পরবর্তী ভিজিট', 'See all': 'সব দেখুন',
  'Add a report': 'রিপোর্ট যোগ করুন', 'Take a photo': 'ছবি তুলুন', 'Choose a file': 'ফাইল নির্বাচন করুন', 'Open': 'খুলুন',
  'Yes, I took it': 'হ্যাঁ, নিয়েছি', 'In 10 minutes': '১০ মিনিটে', 'Skip this dose': 'এই ডোজ এড়িয়ে যান',
  'Coming up': 'আসন্ন', 'Past visits': 'অতীত ভিজিট', 'Answer pre-visit questions': 'ভিজিটের আগের প্রশ্নের উত্তর দিন',
  'Prescription': 'প্রেসক্রিপশন', 'What the doctor said': 'ডাক্তার যা বলেছেন', 'Care plan': 'যত্ন পরিকল্পনা',
  'Key readings': 'মূল রিডিং', 'Reports and documents': 'রিপোর্ট ও নথি',
  'Ask about your health, in any language': 'আপনার স্বাস্থ্য সম্পর্কে, যেকোনো ভাষায় জিজ্ঞাসা করুন', 'New question': 'নতুন প্রশ্ন', 'Past questions': 'অতীত প্রশ্ন', 'Thinking…': 'ভাবছে…',
  'All your medicines': 'আপনার সব ওষুধ', 'No upcoming visits.': 'কোনো আসন্ন ভিজিট নেই।', 'Your family': 'আপনার পরিবার', 'Your groups': 'আপনার গ্রুপ',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'কোনো সক্রিয় প্ল্যান নেই', 'Choose a plan to unlock PAL for you or your family.': 'আপনার বা আপনার পরিবারের জন্য PAL আনলক করতে একটি প্ল্যান বেছে নিন।', 'Choose a plan': 'একটি প্ল্যান বেছে নিন',
  'Family plan': 'ফ্যামিলি প্ল্যান', 'Individual plan': 'ব্যক্তিগত প্ল্যান', 'PAL membership': 'PAL সদস্যপদ', 'Active': 'সক্রিয়', 'Paused': 'থামানো হয়েছে', 'Cancelled': 'বাতিল করা হয়েছে',
  'Pause membership': 'সদস্যপদ থামান', 'Cancel membership': 'সদস্যপদ বাতিল করুন', 'Resume membership': 'সদস্যপদ পুনরায় শুরু করুন', 'Renew membership': 'সদস্যপদ নবায়ন করুন', 'Renews on': 'নবায়নের তারিখ',
  'Makes every screen larger or smaller': 'প্রতিটি স্ক্রিন বড় বা ছোট করে', 'Stronger colours and borders': 'গাঢ় রং ও সীমানা', 'PAL speaks each answer automatically': 'PAL প্রতিটি উত্তর স্বয়ংক্রিয়ভাবে বলে',
  'Show all {n} languages': 'সব {n} ভাষা দেখান', 'Skip the permission question in Ask': 'জিজ্ঞাসায় অনুমতির প্রশ্ন এড়িয়ে যান', 'Manage family access and consents': 'পরিবারের অ্যাক্সেস ও সম্মতি পরিচালনা করুন',
  'Share anonymous usage data': 'বেনামী ব্যবহারের ডেটা শেয়ার করুন', 'A copy of everything PAL holds — coming soon': 'PAL-এর কাছে থাকা সবকিছুর একটি অনুলিপি — শীঘ্রই আসছে',
  'Delete account': 'অ্যাকাউন্ট মুছুন', 'Permanently removes your account and all your data. This cannot be undone.': 'আপনার অ্যাকাউন্ট ও সমস্ত ডেটা স্থায়ীভাবে মুছে ফেলে। এটি আর ফেরানো যাবে না।', 'Name, photo, blood group, ABHA ID': 'নাম, ছবি, রক্তের গ্রুপ, ABHA ID',
  'Sign out of PAL?': 'PAL থেকে সাইন আউট করবেন?', 'You can sign back in any time with your mobile number.': 'আপনি যেকোনো সময় আপনার মোবাইল নম্বর দিয়ে আবার সাইন ইন করতে পারেন।', 'Stay signed in': 'সাইন ইন থাকুন',
  'Delete your account?': 'আপনার অ্যাকাউন্ট মুছবেন?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'এটি আপনার প্রোফাইল, রেকর্ড, ওষুধ, ভিজিট, কথোপকথন এবং আপনার অ্যাকাউন্টের অন্য সবকিছু স্থায়ীভাবে মুছে ফেলে।', 'This cannot be undone.': 'এটি আর ফেরানো যাবে না।',
  'Delete my account': 'আমার অ্যাকাউন্ট মুছুন', 'Deleting…': 'মুছে ফেলা হচ্ছে…', 'Keep my account': 'আমার অ্যাকাউন্ট রাখুন', 'Could not delete your account': 'আপনার অ্যাকাউন্ট মোছা যায়নি',
  // Records page — filters, headings, empty/loading/error states
  'All': 'সব', 'Lab reports': 'ল্যাব রিপোর্ট', 'Prescriptions': 'প্রেসক্রিপশন', 'Visit notes': 'ভিজিট নোট', 'Added by you': 'আপনার যোগ করা',
  'Reports, prescriptions and visit notes.': 'রিপোর্ট, প্রেসক্রিপশন ও ভিজিট নোট।', 'Loading…': 'লোড হচ্ছে…', 'Check': 'যাচাই করুন', "Couldn't load records": 'রেকর্ড লোড করা যায়নি',
  'No records in this view yet. Add a report to get started.': 'এই ভিউতে এখনও কোনো রেকর্ড নেই। শুরু করতে একটি রিপোর্ট যোগ করুন।', 'No readings yet. They appear here as reports are added.': 'এখনও কোনো রিডিং নেই। রিপোর্ট যোগ হলে সেগুলো এখানে দেখা যাবে।', 'Tap any report to see the full result.': 'সম্পূর্ণ ফলাফল দেখতে যেকোনো রিপোর্টে ট্যাপ করুন।',
}

const kn: Pack = {
  'Home': 'ಮುಖಪುಟ', 'Ask': 'ಕೇಳಿ', 'Medicines': 'ಔಷಧಿಗಳು', 'Visits': 'ಭೇಟಿಗಳು', 'Records': 'ದಾಖಲೆಗಳು', 'Family': 'ಕುಟುಂಬ', 'Settings': 'ಸೆಟ್ಟಿಂಗ್‌ಗಳು', 'Help': 'ಸಹಾಯ', 'Notifications': 'ಅಧಿಸೂಚನೆಗಳು',
  'doctor-anchored care': 'ವೈದ್ಯ-ಆಧಾರಿತ ಆರೈಕೆ', 'Viewing your record': 'ನಿಮ್ಮ ದಾಖಲೆ ವೀಕ್ಷಿಸುತ್ತಿದ್ದೀರಿ',
  'Ask PAL': 'PAL ಗೆ ಕೇಳಿ', 'Health records': 'ಆರೋಗ್ಯ ದಾಖಲೆಗಳು', 'Profile': 'ಪ್ರೊಫೈಲ್', 'Reminders': 'ಜ್ಞಾಪನೆಗಳು',
  'Membership': 'ಸದಸ್ಯತ್ವ', 'Reading': 'ಓದುವಿಕೆ', 'Text size': 'ಪಠ್ಯ ಗಾತ್ರ', 'Standard': 'ಪ್ರಮಾಣಿತ', 'Large': 'ದೊಡ್ಡದು', 'Largest': 'ಅತಿ ದೊಡ್ಡದು',
  'High contrast': 'ಹೆಚ್ಚಿನ ಕಾಂಟ್ರಾಸ್ಟ್', 'Read answers aloud': 'ಉತ್ತರಗಳನ್ನು ಗಟ್ಟಿಯಾಗಿ ಓದಿ', 'Language': 'ಭಾಷೆ', 'Privacy': 'ಗೌಪ್ಯತೆ', 'Account': 'ಖಾತೆ',
  'Sign out': 'ಸೈನ್ ಔಟ್', 'Mobile number': 'ಮೊಬೈಲ್ ಸಂಖ್ಯೆ', 'Who can see my record': 'ನನ್ನ ದಾಖಲೆ ಯಾರು ನೋಡಬಹುದು', 'Use my record without asking': 'ಕೇಳದೆ ನನ್ನ ದಾಖಲೆ ಬಳಸಿ',
  'Help improve PAL': 'PAL ಸುಧಾರಿಸಲು ಸಹಾಯ ಮಾಡಿ', 'Download my data': 'ನನ್ನ ಡೇಟಾ ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ', 'Profile and emergency contact': 'ಪ್ರೊಫೈಲ್ ಮತ್ತು ತುರ್ತು ಸಂಪರ್ಕ',
  'Good morning': 'ಶುಭೋದಯ', 'Good afternoon': 'ಶುಭ ಮಧ್ಯಾಹ್ನ', 'Good evening': 'ಶುಭ ಸಂಜೆ',
  'Needs your attention': 'ನಿಮ್ಮ ಗಮನ ಅಗತ್ಯ', 'Latest readings': 'ಇತ್ತೀಚಿನ ರೀಡಿಂಗ್‌ಗಳು', 'Next visit': 'ಮುಂದಿನ ಭೇಟಿ', 'See all': 'ಎಲ್ಲಾ ನೋಡಿ',
  'Add a report': 'ವರದಿ ಸೇರಿಸಿ', 'Take a photo': 'ಫೋಟೋ ತೆಗೆಯಿರಿ', 'Choose a file': 'ಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ', 'Open': 'ತೆರೆಯಿರಿ',
  'Yes, I took it': 'ಹೌದು, ತೆಗೆದುಕೊಂಡೆ', 'In 10 minutes': '10 ನಿಮಿಷದಲ್ಲಿ', 'Skip this dose': 'ಈ ಡೋಸ್ ಬಿಟ್ಟುಬಿಡಿ',
  'Coming up': 'ಮುಂಬರುವ', 'Past visits': 'ಹಿಂದಿನ ಭೇಟಿಗಳು', 'Answer pre-visit questions': 'ಭೇಟಿಗೆ ಮೊದಲಿನ ಪ್ರಶ್ನೆಗಳಿಗೆ ಉತ್ತರಿಸಿ',
  'Prescription': 'ಪ್ರಿಸ್ಕ್ರಿಪ್ಷನ್', 'What the doctor said': 'ವೈದ್ಯರು ಹೇಳಿದ್ದು', 'Care plan': 'ಆರೈಕೆ ಯೋಜನೆ',
  'Key readings': 'ಪ್ರಮುಖ ರೀಡಿಂಗ್‌ಗಳು', 'Reports and documents': 'ವರದಿಗಳು ಮತ್ತು ದಾಖಲೆಗಳು',
  'Ask about your health, in any language': 'ನಿಮ್ಮ ಆರೋಗ್ಯದ ಬಗ್ಗೆ, ಯಾವುದೇ ಭಾಷೆಯಲ್ಲಿ ಕೇಳಿ', 'New question': 'ಹೊಸ ಪ್ರಶ್ನೆ', 'Past questions': 'ಹಿಂದಿನ ಪ್ರಶ್ನೆಗಳು', 'Thinking…': 'ಯೋಚಿಸುತ್ತಿದೆ…',
  'All your medicines': 'ನಿಮ್ಮ ಎಲ್ಲಾ ಔಷಧಿಗಳು', 'No upcoming visits.': 'ಮುಂಬರುವ ಭೇಟಿಗಳಿಲ್ಲ.', 'Your family': 'ನಿಮ್ಮ ಕುಟುಂಬ', 'Your groups': 'ನಿಮ್ಮ ಗುಂಪುಗಳು',
  // Settings — membership, reading, privacy, account, dialogs
  'No active plan': 'ಸಕ್ರಿಯ ಪ್ಲಾನ್ ಇಲ್ಲ', 'Choose a plan to unlock PAL for you or your family.': 'ನಿಮಗಾಗಿ ಅಥವಾ ನಿಮ್ಮ ಕುಟುಂಬಕ್ಕಾಗಿ PAL ಅನ್‌ಲಾಕ್ ಮಾಡಲು ಪ್ಲಾನ್ ಆಯ್ಕೆಮಾಡಿ.', 'Choose a plan': 'ಪ್ಲಾನ್ ಆಯ್ಕೆಮಾಡಿ',
  'Family plan': 'ಕುಟುಂಬ ಪ್ಲಾನ್', 'Individual plan': 'ವೈಯಕ್ತಿಕ ಪ್ಲಾನ್', 'PAL membership': 'PAL ಸದಸ್ಯತ್ವ', 'Active': 'ಸಕ್ರಿಯ', 'Paused': 'ವಿರಾಮಗೊಳಿಸಲಾಗಿದೆ', 'Cancelled': 'ರದ್ದುಗೊಳಿಸಲಾಗಿದೆ',
  'Pause membership': 'ಸದಸ್ಯತ್ವ ವಿರಾಮಗೊಳಿಸಿ', 'Cancel membership': 'ಸದಸ್ಯತ್ವ ರದ್ದುಗೊಳಿಸಿ', 'Resume membership': 'ಸದಸ್ಯತ್ವ ಮತ್ತೆ ಪ್ರಾರಂಭಿಸಿ', 'Renew membership': 'ಸದಸ್ಯತ್ವ ನವೀಕರಿಸಿ', 'Renews on': 'ನವೀಕರಣ ದಿನಾಂಕ',
  'Makes every screen larger or smaller': 'ಪ್ರತಿ ಸ್ಕ್ರೀನ್ ಅನ್ನು ದೊಡ್ಡದಾಗಿ ಅಥವಾ ಚಿಕ್ಕದಾಗಿ ಮಾಡುತ್ತದೆ', 'Stronger colours and borders': 'ಗಾಢ ಬಣ್ಣಗಳು ಮತ್ತು ಅಂಚುಗಳು', 'PAL speaks each answer automatically': 'PAL ಪ್ರತಿ ಉತ್ತರವನ್ನು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಹೇಳುತ್ತದೆ',
  'Show all {n} languages': 'ಎಲ್ಲಾ {n} ಭಾಷೆಗಳನ್ನು ತೋರಿಸಿ', 'Skip the permission question in Ask': 'ಕೇಳಿ ನಲ್ಲಿ ಅನುಮತಿ ಪ್ರಶ್ನೆಯನ್ನು ಬಿಟ್ಟುಬಿಡಿ', 'Manage family access and consents': 'ಕುಟುಂಬ ಪ್ರವೇಶ ಮತ್ತು ಒಪ್ಪಿಗೆಗಳನ್ನು ನಿರ್ವಹಿಸಿ',
  'Share anonymous usage data': 'ಅನಾಮಧೇಯ ಬಳಕೆ ಡೇಟಾ ಹಂಚಿಕೊಳ್ಳಿ', 'A copy of everything PAL holds — coming soon': 'PAL ಬಳಿ ಇರುವ ಎಲ್ಲದರ ಪ್ರತಿ — ಶೀಘ್ರದಲ್ಲೇ ಬರಲಿದೆ',
  'Delete account': 'ಖಾತೆ ಅಳಿಸಿ', 'Permanently removes your account and all your data. This cannot be undone.': 'ನಿಮ್ಮ ಖಾತೆ ಮತ್ತು ಎಲ್ಲಾ ಡೇಟಾವನ್ನು ಶಾಶ್ವತವಾಗಿ ಅಳಿಸುತ್ತದೆ. ಇದನ್ನು ಹಿಂಪಡೆಯಲಾಗುವುದಿಲ್ಲ.', 'Name, photo, blood group, ABHA ID': 'ಹೆಸರು, ಫೋಟೋ, ರಕ್ತದ ಗುಂಪು, ABHA ID',
  'Sign out of PAL?': 'PAL ನಿಂದ ಸೈನ್ ಔಟ್ ಮಾಡುವುದೇ?', 'You can sign back in any time with your mobile number.': 'ನೀವು ಯಾವಾಗ ಬೇಕಾದರೂ ನಿಮ್ಮ ಮೊಬೈಲ್ ಸಂಖ್ಯೆಯಿಂದ ಮತ್ತೆ ಸೈನ್ ಇನ್ ಮಾಡಬಹುದು.', 'Stay signed in': 'ಸೈನ್ ಇನ್ ಆಗಿರಿ',
  'Delete your account?': 'ನಿಮ್ಮ ಖಾತೆ ಅಳಿಸುವುದೇ?', 'This permanently deletes your profile, records, medicines, visits, conversations and everything else in your account.': 'ಇದು ನಿಮ್ಮ ಪ್ರೊಫೈಲ್, ದಾಖಲೆಗಳು, ಔಷಧಿಗಳು, ಭೇಟಿಗಳು, ಸಂಭಾಷಣೆಗಳು ಮತ್ತು ನಿಮ್ಮ ಖಾತೆಯ ಉಳಿದ ಎಲ್ಲವನ್ನೂ ಶಾಶ್ವತವಾಗಿ ಅಳಿಸುತ್ತದೆ.', 'This cannot be undone.': 'ಇದನ್ನು ಹಿಂಪಡೆಯಲಾಗುವುದಿಲ್ಲ.',
  'Delete my account': 'ನನ್ನ ಖಾತೆ ಅಳಿಸಿ', 'Deleting…': 'ಅಳಿಸಲಾಗುತ್ತಿದೆ…', 'Keep my account': 'ನನ್ನ ಖಾತೆ ಇರಿಸಿ', 'Could not delete your account': 'ನಿಮ್ಮ ಖಾತೆ ಅಳಿಸಲಾಗಲಿಲ್ಲ',
  // Records page — filters, headings, empty/loading/error states
  'All': 'ಎಲ್ಲಾ', 'Lab reports': 'ಲ್ಯಾಬ್ ವರದಿಗಳು', 'Prescriptions': 'ಪ್ರಿಸ್ಕ್ರಿಪ್ಷನ್‌ಗಳು', 'Visit notes': 'ಭೇಟಿ ಟಿಪ್ಪಣಿಗಳು', 'Added by you': 'ನೀವು ಸೇರಿಸಿದವು',
  'Reports, prescriptions and visit notes.': 'ವರದಿಗಳು, ಪ್ರಿಸ್ಕ್ರಿಪ್ಷನ್‌ಗಳು ಮತ್ತು ಭೇಟಿ ಟಿಪ್ಪಣಿಗಳು.', 'Loading…': 'ಲೋಡ್ ಆಗುತ್ತಿದೆ…', 'Check': 'ಪರಿಶೀಲಿಸಿ', "Couldn't load records": 'ದಾಖಲೆಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗಲಿಲ್ಲ',
  'No records in this view yet. Add a report to get started.': 'ಈ ವೀಕ್ಷಣೆಯಲ್ಲಿ ಇನ್ನೂ ಯಾವುದೇ ದಾಖಲೆಗಳಿಲ್ಲ. ಪ್ರಾರಂಭಿಸಲು ವರದಿ ಸೇರಿಸಿ.', 'No readings yet. They appear here as reports are added.': 'ಇನ್ನೂ ಯಾವುದೇ ರೀಡಿಂಗ್‌ಗಳಿಲ್ಲ. ವರದಿಗಳು ಸೇರಿಸಿದಾಗ ಅವು ಇಲ್ಲಿ ಕಾಣಿಸುತ್ತವೆ.', 'Tap any report to see the full result.': 'ಪೂರ್ಣ ಫಲಿತಾಂಶ ನೋಡಲು ಯಾವುದೇ ವರದಿಯ ಮೇಲೆ ಟ್ಯಾಪ್ ಮಾಡಿ.',
}

const PACKS: Record<string, Pack> = { hi, mr, gu, ta, te, bn, kn }

/** Translate an English UI string for the current language (falls back to English). */
export function translate(lang: string, en: string): string {
  return PACKS[lang]?.[en] ?? en
}

export function useUiT() {
  const [lang, setLang] = useState('en')
  useEffect(() => {
    const read = () => setLang(localStorage.getItem('pal_preferred_lang') || 'en')
    read()
    const h = () => read()
    window.addEventListener('storage', h)
    window.addEventListener('pal-uiprefs', h)
    return () => { window.removeEventListener('storage', h); window.removeEventListener('pal-uiprefs', h) }
  }, [])
  const t = useCallback((en: string) => translate(lang, en), [lang])
  return { t, lang }
}
