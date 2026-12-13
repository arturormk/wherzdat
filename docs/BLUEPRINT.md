# BLUEPRINT.md

# A Physical Inventory and Location System

## 1. Purpose

This project explores the development of a personal inventory system for physical possessions, particularly computer equipment, electronic components, tools, cameras, telescopes, accessories, cables, and the many miscellaneous objects that accumulate around technical hobbies and professional activities.

Its principal purpose is simple:

**Help people know what they have and where to find it.**

The system should make it easy to catalogue possessions, associate them with physical containers, find them later, reorganize their storage, and recover from the inevitable discrepancies between the inventory and physical reality.

It is not primarily an accounting, warehouse management, purchasing, or stock-control system.

It should not demand the administrative discipline expected of a commercial warehouse. The inventory is a practical representation of the physical world, maintained by people who have other things to do.

The system should be useful even when its records are incomplete, approximate, outdated, or inconsistently described.

It should also benefit from modern computer vision and artificial intelligence, including the ability to identify physical labels from photographs, recognize objects, enrich inventory records, and interact with the inventory through natural language.

An important design principle is that **AI should improve the inventory without becoming necessary for ordinary inventory operations**.

Conventional database search, browsing, and editing should remain useful even without AI services.

The application will be a hosted service, accessible through a web browser from desktop computers, phones, and other suitable devices. A standards-based API and MCP interface will allow external software and AI agents to interact with the same inventory.

This document describes our current understanding of the application, the experiences we want it to support, and the empirical observations that have shaped the concept.

It is not an immutable implementation specification.

Development should remain empirical: implement useful capabilities, use them with real possessions, observe where they work or fail, and refine the application accordingly.

---

## 2. Fundamental Design Philosophy

### 2.1 Minimize bookkeeping friction

The usefulness of an inventory depends on its being maintained.

A perfect inventory that takes too much effort to update will eventually become inaccurate and useless.

Routine interactions should therefore require as few steps as practical.

For example, moving an item into another labelled container should require little more than identifying the item and specifying the destination container's letter code, or scanning its label.

Moving an entire container should automatically move everything it contains, without individually editing those objects.

The system should not insist on detailed quantities, technical classifications, purchase information, or other metadata merely to record that something exists.

### 2.2 Represent reality without forcing reality to conform

Different people organize their possessions differently.

Some keep electronic components carefully separated by type. Others have drawers containing mixtures of tools, connectors, adapters, and unidentified parts.

Both arrangements are legitimate.

The system should support disciplined organization without demanding it.

A Ziploc bag may contain one particular type of resistor, while a drawer may contain several loose items together with smaller labelled containers.

A container may have organized positions for some subcontainers while containing other objects without any assigned coordinates.

### 2.3 Accept approximate knowledge

The inventory need not represent the exact physical state of every possession at every moment.

Someone may take a screwdriver from a drawer, use it for an hour, and return it without ever interacting with the application.

That is normal operation.

The inventory describes where things are expected to be found, subject to ordinary human behavior.

Some entries may represent approximate quantities or vaguely identified collections.

A user might record:

- A USB hub.
- Three similar HDMI adapters.
- Approximately 200 1 MΩ resistors.
- A bag containing assorted ¼ W resistors.
- Several unidentified electronic modules.

All are valid inventory entries.

Discrepancies can be corrected when encountered, without requiring formal stock reconciliation.

### 2.4 Physical identity is permanent

Containers and other labelled objects may move, change contents, or acquire new descriptions.

Their physical identifiers remain unchanged.

A label's pronounceable code, colour, and ArUco marker assignment are permanent properties of that label.

The identifier must not encode a location or category that could later become incorrect.

### 2.5 History enables freedom

Users and AI agents should be able to modify the inventory extensively.

Rather than attempting to prevent every possible incorrect edit, the application should maintain a versioned history that supports inspection, comparison, and reversal of changes.

This approach encourages experimentation, bulk editing, and agent-assisted reorganization.

A history system is not a substitute for authentication, backups, or sensible boundaries on destructive infrastructure operations. It is the foundation for making ordinary inventory modifications auditable and reversible.

### 2.6 The blueprint is a checkpoint, not a contract

The project should evolve in response to experience.

The concepts described here represent useful expectations and observations, not a requirement to implement every capability exactly as imagined.

Features may be simplified, revised, postponed, or discarded as practical use reveals better approaches.

---

## 3. Physical Organization

### 3.1 Hierarchical containers

The central physical model is a hierarchy of containers.

A container can belong to another container, forming an arbitrarily deep hierarchy, subject to practical and data-integrity constraints.

For example:

    Home
      Workshop
        Shelving unit
          Plastic storage box
            Ziploc bag
              Assorted resistors

Or:

    Workshop
      Drawer cabinet
        Drawer
          USB hub
          USB cable
          Ziploc bag
            Connectors

A room, cabinet, shelf, box, drawer, case, bag, compartment, or other suitable storage location can be represented as a container.

The distinction between conventional locations and movable containers may matter for presentation or particular operations, but need not require fundamentally different containment mechanisms.

### 3.2 Mixed contents

A container may hold:

- Other containers.
- Individual inventory items.
- Collective inventory entries.
- Any mixture of the above.

There is no requirement that physical containers form separate branches from ordinary items.

There is also no requirement that terminal containers hold only one kind of item.

Putting one item type per Ziploc bag may be a useful organizational practice, but it is a user choice rather than a database constraint.

### 3.3 Optional addresses within a parent

Some containers have structured internal positions.

A cabinet might have three columns and thirteen rows of drawers.

A shelving unit might have numbered shelf positions.

A storage case might have several addressable compartments.

A subcontainer may therefore have optional integer coordinates relative to its parent.

For example:

    Container: BOBI
    Parent: Drawer cabinet MUJI
    Column: 2
    Row: 5

The coordinates describe BOBI's position within MUJI, not an intrinsic property of BOBI.

If BOBI moves to another cabinet or position, its identifier remains the same while its parent and coordinates change.

Coordinates need not be present for every child of a container.

A cabinet can contain some positionally addressed drawers and other unpositioned contents.

The initial model may use column and row integers, but should not unnecessarily prevent future extensions to other address systems.

Where a parent defines unique physical slots, the application should prevent contradictory occupancy assignments unless the arrangement explicitly permits them.

### 3.4 Movement

Moving a container changes its parent and possibly its coordinates.

Its descendants move implicitly with it.

Moving an ordinary inventory item changes the container to which that item belongs.

The operation should be simple enough to perform from a phone, using the destination's pronounceable code or marker.

Movement does not imply purchase, consumption, ownership transfer, or any other stock-management event.

The application should retain movement history through its versioning system.

### 3.5 Uncontained and temporarily displaced objects

An item may be created before its location is known.

It may also temporarily have no assigned container.

The application should support this without inventing a physical location.

However, ordinary short-term use does not require updating the inventory.

If a tool is removed from its drawer, used, and returned, no inventory operation is necessary.

More formal temporary relocation can be handled through checkout sessions and planned collections.

---

## 4. Inventory Entries

### 4.1 Individual and collective records

An inventory entry represents something a user wants to know about or find.

It may describe:

- One identifiable physical object.
- Several indistinguishable objects.
- An approximate quantity.
- A heterogeneous collection.
- An incompletely identified object or collection.

For example:

    USB-C hub

    Twenty 1 MΩ resistors

    Approximately 100 assorted screws

    Several unidentified circuit boards

    A bag of mixed resistors

An inventory record does not need to be an exact product definition.

There is no requirement to track each unit of a collective entry individually.

### 4.2 Duplicating and dividing entries

The application should make duplicating an inventory entry easy.

Duplicating an entry is the natural way to represent dividing a collection or quantity between locations.

For example, a user with approximately 100 resistors in one bag may:

1. Duplicate the entry.
2. Edit the original and duplicate side by side.
3. Change the descriptions or quantities to approximately 80 and 20.
4. Move one of the resulting entries into another container.

No specialized stock-splitting logic or quantity conservation rules are required.

The system may preserve the duplication relationship in its history.

The user is responsible for making the resulting records useful, rather than satisfying accounting constraints.

### 4.3 Incomplete identification

An inventory record may begin with little more than a photograph and a rough description.

For example:

    Small black electronic module

Later, a user or AI agent might identify it as a particular USB-to-serial converter and add technical details.

Information should be allowed to improve incrementally.

Creating an inventory entry should not require completing a category-specific form.

---

## 5. Physical Labels

### 5.1 Purpose

Physical labels connect the digital inventory with the actual physical world.

They support:

- Human identification.
- Fast location and navigation.
- Manual code entry.
- Camera-based recognition.
- Detection of multiple containers in photographs.
- Verification of physical arrangements.

Labels are especially useful for movable containers, such as plastic drawers, boxes, equipment cases, and Ziploc bags.

They can be printed on ordinary adhesive label sheets or on heavier paper for insertion into transparent bags.

### 5.2 Label composition

The label design has three redundant identifying elements:

**Pronounceable letter code**

A unique identifier using uppercase letters, intended to be readable, memorable, and relatively easy to communicate.

The current label-generation scheme uses alternating consonants and vowels.

Four-letter codes are preferred initially, with longer codes becoming available as the namespace grows.

Three-letter identifiers remain a possible option for selected uses.

**Background colour**

One of a small number of visually distinctive colours.

Colour helps people find a particular label among many similar containers and provides an additional recognition signal for computer vision.

**ArUco marker**

A small black-and-white machine-readable marker.

The marker primarily provides image localization, orientation, approximate scale, and a hash-like restriction of possible label identities.

It does not have to uniquely identify the container by itself.

Labels may also be created without a marker where a machine-readable symbol is undesirable or impractical.

### 5.3 Established experimental label format

The successful initial experiment used:

- A custom monospaced, monoline, license-plate-style uppercase font.
- Four-letter CVCV or VCVC identifiers.
- Six background colours.
- OpenCV's `DICT_4X4_100` marker dictionary.
- A white marker holder positioned to the right of the lettering.
- Lettering and marker centered together on the label.

The font was designed to have distinctive, easily recognizable uppercase letters.

Its monospaced character cells allow the recognition software to examine predictable positions relative to the detected ArUco marker.

The six colours used in the proof of concept were:

| Colour | RGB hexadecimal |
|---|---|
| Yellow | `#EBE600` |
| Blue | `#78A5F0` |
| Orange | `#F0960F` |
| Cyan | `#4BD2D2` |
| Pink | `#FF5AA5` |
| Green | `#5AC378` |

These are established prototype values, not necessarily immutable choices for all future labels.

### 5.4 Index-based label generation

The tested generator treats every label as an index in a deterministic sequence.

The letter code, colour, and ArUco marker ID are derived from that index.

The mapping between identifiers and indices is reversible.

A keyed permutation makes consecutive numeric indices produce unrelated-looking letter codes.

The prototype supports a namespace approximately structured as follows:

| Index range | Identifier length |
|---|---|
| 0–19,999 | Four letters |
| 20,000–269,999 | Five letters |
| 270,000–2,269,999 | Six letters |

A blocklist reserves some undesirable identifiers, which are never printed or accepted as issued labels.

Colours cycle with the label index.

ArUco assignments are balanced so that every block of 600 indices contains each combination of six colours and 100 markers exactly once.

This allows small markers to serve as visual hashes without restricting the number of unique container identities to the number of ArUco patterns.

The issued-label range provides an additional constraint for image recognition.

### 5.5 Label printing

The system should support printing labels in batches.

Standard A4 precut sticker sheets are a natural starting point, with known sheet layouts and dimensions.

The initial successful physical experiment used Avery J8651 labels, approximately 38.1 × 21.17 mm.

The label generator should support other templates and sheet sizes.

The physical labels can be printed before the corresponding inventory records exist.

A label becomes associated with a container or other object when the user puts it into service.

Labels may be reprinted when damaged without changing their identifiers.

The system should preserve the generation scheme for already issued labels so future changes to the generator do not invalidate existing physical labels.

---

## 6. Photographic Container Recognition

### 6.1 General concept

The application should be able to examine a photograph containing multiple labelled containers.

For example, a user photographs a cabinet of small plastic drawers.

The application detects the labels, identifies the containers, estimates their positions, and compares the observed arrangement with the inventory.

A drawer may have moved from one slot to another.

A drawer previously believed to belong to another cabinet may now be visible.

A previously recorded drawer may not be detected.

The application can propose corresponding updates.

### 6.2 Recognition pipeline

The existing proof of concept establishes a useful approach:

1. Detect ArUco markers.
2. Use detected marker geometry to locate the surrounding labels.
3. Determine the expected positions of individual letter cells.
4. Compare the observed character shapes with templates from the label generator.
5. Restrict candidate identifiers using the ArUco marker.
6. Use colour as an additional identification signal.
7. Identify labels and report recognition confidence.
8. Derive relative physical positions from their image coordinates.

The current implementation uses standard computer-vision techniques rather than an AI language or vision model.

This is desirable because it allows ordinary photographic inventory operations to function without paid AI inference.

### 6.3 Colour and OCR cooperation

Colour is an aid to recognition, not an authoritative identifier.

Lighting, flash reflections, exposure, and camera processing can alter apparent colours.

The system can use the marker's white and black regions for basic normalization and confidently identified labels as references for other colours in the same photograph.

Where appropriate, multiple photographs can cooperate.

For example, the user might take a close-up photograph that allows reliable character recognition, followed by a wider photograph that establishes the positions of many containers.

The application can combine information from both.

The system should not require sophisticated colour-management infrastructure merely to classify a small number of strongly contrasting colours.

### 6.4 Spatial interpretation

Computer vision can determine where labels appear in an image.

That is not quite the same as determining their physical containment relationships.

For example, detecting that one label is below another does not automatically establish that both containers belong to the same parent.

The application should distinguish visual observations from the physical structure already recorded in its database.

For regular drawer arrays, grouping labels into columns and sorting vertically may be sufficient.

Other arrangements may require different spatial interpretation.

The application may use a known parent container, existing coordinates, or user input to reconcile observations with the hierarchy.

### 6.5 Review and reconciliation

Photographic recognition should produce observations and proposed changes.

Where evidence is clear, the application may support accepting multiple proposed changes together.

When labels are ambiguous or missing, it should make the uncertainty visible rather than silently changing the inventory.

Not detecting a label does not prove that the corresponding container is absent.

The original photograph should remain available as a record of what was observed.

### 6.6 Proof-of-concept results

A physical experiment conducted on December 13, 2026 demonstrated the feasibility of the label-recognition approach.

Thirty-nine labels were printed and attached to plastic drawers in three stacks of different heights.

A single photograph measuring 1836 × 4080 pixels was captured using a phone with flash.

The ArUco markers appeared only about 15–24 pixels wide.

The conventional OpenCV reader:

- Detected all 39 markers.
- Correctly identified all 39 labels.
- Correctly determined their columns and row positions.
- Classified 37 of 39 label colours correctly.
- Completed processing in approximately 16 seconds on a desktop CPU using unoptimized Python.

The candidate population contained all 20,000 possible four-letter labels, not merely the 39 physically printed.

At reduced image resolutions, failures appeared primarily in marker detection.

Incorrect identifications in degraded tests were flagged as uncertain rather than confidently accepted.

An important implementation finding was that affine geometry with a small scale search worked better than perspective transformation derived from the corners of very small markers.

Detection also benefited from lowering OpenCV's minimum marker perimeter threshold and detecting markers at multiple image scales.

These findings are documented in the accompanying `labels-proof-of-concept.md` report and associated prototype scripts.

They provide strong initial evidence for feasibility, but do not constitute a complete reliability study.

Further testing should include oblique photographs, changing illumination, reflections, occlusion, different label sizes, and longer identifiers.

---

## 7. Photographic Inventory Creation

### 7.1 Photographing contents

A second photographic workflow concerns the objects inside containers rather than the containers themselves.

A user should be able to photograph the contents of a drawer, box, case, or bag and ask an AI agent to identify what is present.

The contents may be photographed in place or spread out on a table for better visibility.

For example, the user might:

1. Open a drawer.
2. Spread its contents on a workbench.
3. Take one or more photographs.
4. Identify the source container.
5. Ask the application or an AI agent to catalogue the objects.
6. Review or correct the proposed inventory entries.
7. Save the resulting entries under the source container.

The photographic arrangement does not necessarily represent a physical relocation of the objects.

The user may simply have spread them out temporarily to photograph them.

### 7.2 AI-generated entries

The AI may propose:

- Item names.
- Descriptions.
- Approximate quantities.
- Categories.
- Tags.
- Technical characteristics.
- Search terms and aliases.
- Cropped photographs of individual objects.

The user should be able to accept, edit, merge, or discard proposals.

The workflow should recognize that some objects may already exist in the inventory.

Repeatedly photographing a container should not automatically create duplicate records for everything visible.

Incomplete identification is acceptable.

For example, an AI may record an unidentified circuit board instead of inventing a product name.

No universal confidence-management system is required for inventory metadata. The user can define verification fields or other conventions if desired.

### 7.3 Images as primary inventory material

Photographs are not merely decorative attachments.

They are a potentially rich source of information that can be examined again as AI capabilities improve.

An initially vague inventory record can later be enriched without requiring the user to physically retrieve and photograph the object again.

The application should retain original images where practical and make suitable image resolutions or crops available to human users, conventional image-processing software, and AI agents.

A photograph may depict several items, an entire container, or multiple containers.

The information model should not assume that every photograph belongs exclusively to one item record.

---

## 8. Inventory Information Model

### 8.1 Common fields

Inventory records will have a small set of broadly useful fields, such as:

- Short name.
- Description.
- Photographs.
- Tags.
- Category or categories.
- Current container.
- Custom key-value properties.
- Notes and attachments.

A record may additionally contain information such as:

- Manufacturer.
- Model.
- Serial number.
- Product page URL.
- Amazon product URL.
- Invoice.
- Manual.
- Datasheet.
- Purchase information.
- Technical specifications.
- Related inventory entries.

The application should not impose a universal list of required metadata beyond what is necessary to identify and maintain a record.

### 8.2 User-defined fields

Users should be able to define fields relevant to their interests.

Fields may have different value types, including:

- Text.
- Long or rich text.
- Numbers.
- Numbers with units.
- Dates and times.
- Boolean values.
- Enumerated choices.
- URLs.
- Files.
- Images.
- References to other records.

The exact initial set of field types can be refined during implementation.

Typed fields should support ordinary database querying and indexing.

For example, a search for resistors rated at least 0.5 W should not require an AI call if the relevant power ratings have been recorded as numeric fields.

### 8.3 Hierarchical category schemas

Categories may define suggested sets of fields.

For example:

    Electronic components
      Manufacturer
      Part number
      Datasheet
      Package

      Resistors
        Resistance
        Tolerance
        Power rating
        Technology

      Connectors
        Connector family
        Pitch
        Pin count
        Gender

A category may inherit suggested fields from its ancestors.

The purpose of these schemas is to make information entry, display, and search more convenient.

They are not strict validation rules requiring every record to supply all suggested fields.

Users should be able to add additional fields to individual records.

### 8.4 Schema evolution

Changing a category schema should not automatically alter existing inventory records.

Adding a field to a category should not silently populate that field throughout the inventory.

Renaming or restructuring fields should preserve access to existing values.

Where a schema transition requires changing existing records, the user may perform the changes manually or ask an MCP-connected agent to do so.

The ordinary versioning system should record these transformations and support their reversal.

Schema definitions, field values, and the presentation of those values should remain conceptually separate.

---

## 9. Customizable Record Pages

Inventory entries should support customizable presentation rather than being limited to a generic database form.

A user may want an oscilloscope record to display photographs, technical specifications, attached manuals, and notes in a particular arrangement.

A telescope record might display optical characteristics and photographs.

A resistor record might emphasize electrical properties and datasheets.

The application should explore a page-oriented presentation system assembled from reusable content blocks.

Possible blocks include:

- Text and rich text.
- Photographs and galleries.
- Property tables.
- Selected individual fields.
- File attachments.
- Links.
- Related inventory entries.
- Location and containment information.

Category schemas may also suggest page layouts.

Individual records should be able to customize their presentation.

This should not mean that each page becomes an independent, unstructured source of information.

Where a page displays a structured record field, it should reference that field rather than duplicate its value.

Information should remain searchable whether or not a particular page layout displays it.

The page editor need not be fully developed in the first version, but the distinction between record data and presentation should be preserved.

---

## 10. Finding Things

### 10.1 Conventional search

The ordinary search system should work without AI.

It should index names, descriptions, tags, aliases, category information, structured fields, and other relevant text.

Search results should identify where each object is believed to be located.

A result might show:

    USB-C to HDMI adapter

    Workshop
      Drawer cabinet
        Drawer BOBI
          Ziploc bag MAVO

Where a container has coordinates, those should be displayed as additional navigation information.

Colour can help the user visually identify the relevant label.

### 10.2 Search across containers

A user should be able to inspect a container and see everything it contains, including nested containers and their contents.

A search for a particular component may return multiple entries stored in different places.

The application should make it easy to move from an item record to its container and then to the surrounding hierarchy.

### 10.3 Exploratory discovery

Sometimes the user doesn't know the name of the object being sought.

For example:

"Do I have something that would let me connect this old VGA monitor to my laptop?"

Or:

"Where did I put the small board that converts USB to serial?"

AI agents may help interpret these questions and search the inventory.

Over time, agent-generated descriptions and aliases should also improve conventional search.

The goal is not to make every search depend on AI, but to use AI to make the underlying inventory increasingly understandable.

### 10.4 Logical collections and relationships

Not every useful grouping corresponds to a physical container.

An astrophotography setup may require a camera, telescope adapter, laptop, cables, and power supplies that are normally stored in different places.

The application should support logical relationships or collections independently of physical containment.

These collections can help users discover related objects or assemble equipment for particular purposes.

---

## 11. Planned Containers, Packing, and Checkout

### 11.1 Normal use requires no checkout

The inventory is not expected to track every temporary removal.

A tool used briefly and returned to its original location requires no operation.

However, some activities justify deliberately tracking temporary collections of items.

Examples include:

- Preparing equipment for an installation.
- Packing a travel case.
- Assembling a telescope observing kit.
- Collecting tools for a repair.
- Preparing an emergency evacuation bag.

### 11.2 Planned contents

A planned collection describes objects that are intended to be used or packed together, regardless of where they are currently stored.

It may be associated with an actual physical container.

For example, a bug-out bag may physically exist and currently be empty while the system retains its intended contents.

When the user decides to prepare the bag, the application displays the required objects and their current known locations.

Planned membership does not automatically alter physical containment.

An item can belong to multiple planned collections without being physically present in multiple containers.

### 11.3 Packing sessions

A packing or checkout session represents a particular execution of a planned collection.

The session may record which items have been collected and which are still missing.

Multiple sessions may be active simultaneously.

For example, the user could be preparing two installation cases for different jobs.

The system should make it easy to see which items are expected in each case.

### 11.4 Returning items

When packing physical equipment into a temporary case, the application should preserve information about where each item belongs when the activity ends.

On returning home, the user can open the session and work through a return checklist.

The application tells the user where to put each object.

The original storage destination should not be lost simply because the object has been temporarily packed or moved.

A reusable collection template and a particular packing session are distinct concepts.

The former describes what is needed; the latter records what happened during a specific use.

### 11.5 Physical reality remains approximate

A checkout list need not imply that every listed object has already been physically moved.

The application should distinguish planned items, packed items, and objects returned to their normal places.

The exact interaction model should be refined through real use rather than requiring users to perform unnecessary bookkeeping.

---

## 12. Web Application

### 12.1 Hosted architecture

The inventory will be a hosted service accessible through ordinary web browsers.

The database and stored media should be available to authorized clients through a common backend.

The same inventory should be accessible from phones and desktop computers.

The system should not require maintaining separate authoritative databases for different devices.

### 12.2 Mobile experience

Mobile use is especially important because most inventory interactions happen near the physical objects.

The mobile interface should emphasize:

- Searching for objects.
- Entering or scanning container codes.
- Inspecting container contents.
- Moving items and containers.
- Capturing photographs.
- Creating inventory entries.
- Reviewing AI-proposed entries.
- Photographing drawer arrangements.
- Managing packing and return lists.

All ordinary CRUD operations should remain available.

The interface should avoid long forms for routine tasks.

### 12.3 Desktop experience

The desktop interface can emphasize activities that benefit from more screen space:

- Browsing large container hierarchies.
- Editing many records.
- Comparing records side by side.
- Managing custom fields and schemas.
- Designing record pages.
- Viewing and organizing photographs.
- Printing labels.
- Reviewing version history.
- Performing bulk changes.
- Reviewing photographic reconciliation results.

The desktop and mobile experiences may be different interfaces to the same application rather than entirely independent software projects.

### 12.4 Offline considerations

The hosted service is authoritative, but temporary loss of connectivity may occur.

Offline search, movement capture, or photography could eventually be useful.

However, offline editing introduces synchronization and conflict-handling problems.

The initial implementation need not provide comprehensive offline operation.

The requirement should be reconsidered based on practical use.

---

## 13. MCP and AI-Agent Integration

### 13.1 MCP as a first-class capability

The hosted service should expose a remote MCP interface suitable for AI agents.

The application should not depend on a particular model provider or agent implementation.

The same fundamental inventory capabilities available through the web interface should be accessible programmatically.

Potential MCP capabilities include:

- Searching for inventory entries.
- Reading individual entries.
- Navigating the container hierarchy.
- Finding an item's location.
- Inspecting container contents.
- Creating and editing entries.
- Moving items and containers.
- Duplicating records.
- Reading and modifying custom fields.
- Managing categories and schemas.
- Retrieving photographs.
- Performing bulk updates.
- Examining and comparing historical versions.
- Creating planned collections and packing sessions.

These are conceptual capabilities rather than a fixed MCP tool specification.

### 13.2 Photographic access

AI agents should be able to inspect inventory photographs at appropriate resolutions.

An agent browsing many records might initially request thumbnails.

When it needs to identify a component, read a manufacturer's marking, or examine a connector, it should be able to request a larger image or a crop of a particular region.

This avoids transferring or processing full-resolution images unnecessarily.

The image facilities should also support conventional processing where useful.

### 13.3 AI-assisted enrichment

Agents may improve records by:

- Identifying objects.
- Writing descriptions.
- Adding tags and aliases.
- Extracting technical characteristics.
- Suggesting categories.
- Finding possible duplicate records.
- Associating related inventory entries.
- Searching for relevant product information.
- Performing schema migrations.

Such operations should remain ordinary, versioned database edits.

The system need not maintain a complicated universal mechanism for determining whether information is correct.

Users may establish their own verification conventions using custom fields.

### 13.4 Agent editing freedom

Agents should be treated as capable editors rather than permanently restricted to read-only operations.

They may perform substantial changes to records, categories, collections, and metadata.

The application should rely on atomic operations, optimistic concurrency, version history, and rollback to make these changes manageable.

Authentication and authorization should still determine which inventory an agent can access.

Full editing access through the application is not the same as unrestricted access to the operating system, database administration, or underlying storage infrastructure.

### 13.5 ChatGPT integration

A particularly desirable experience is being able to access the hosted inventory from ChatGPT, including on a phone.

A user might ask:

"Where is my USB-C hub?"

Or:

"Do I own any 12 V power supplies suitable for this device?"

Or:

"Look at this photograph and tell me whether I already have something like this."

The application should expose standards-based integration interfaces so that external clients can use it wherever those clients support remote MCP connections.

Specific ChatGPT client capabilities may change over time and should not determine the application's internal architecture.

If direct MCP access is unavailable in a particular client, the inventory's own web interface could provide AI-assisted interactions through a backend integration.

---

## 14. Camera-Based Navigation and Augmented Reality

### 14.1 Purpose

A possible future interface would let users point their phone camera at labelled containers and see inventory information overlaid on the live image.

For example, a user points the phone at a cabinet of drawers.

The application recognizes the visible labels and displays brief descriptions of their contents.

Tapping an overlay opens the corresponding container.

Searching for a particular object could highlight the drawer where it is believed to be stored.

### 14.2 Marker-based overlays

The existing ArUco labels provide a natural starting point.

They give the system image coordinates, approximate scale, and orientation.

A first implementation need not use sophisticated three-dimensional augmented reality.

It could display a live camera feed with ordinary two-dimensional overlays positioned relative to detected markers.

This could be implemented through browser camera APIs, computer vision, and graphical overlays.

Full WebXR or other spatial AR technologies may be explored later where suitable.

### 14.3 Recognition and tracking

The existing offline reader is not optimized for processing every frame of a live video feed.

A possible approach is to distinguish marker detection and tracking from more expensive label identification.

A label might be identified once, then tracked across subsequent frames until it disappears or its identification becomes uncertain.

Full-resolution still photographs could be requested when the live image does not contain enough information.

Actual performance and usability must be established experimentally.

### 14.4 Visual navigation

Useful AR-related workflows might include:

- Showing drawer contents over the live image.
- Highlighting the container containing a searched-for item.
- Detecting drawers in unexpected positions.
- Showing a cabinet's planned or recorded arrangement.
- Helping users visually reconcile the physical cabinet with the inventory.

This feature is exploratory rather than a requirement for an initial usable application.

---

## 15. Atomic Updates and Concurrency

### 15.1 Record-level atomicity

Each inventory record should be updated atomically.

An edit involving several fields of the same record must either succeed completely or fail without partially modifying the record.

The same rule applies whether the editor is a human user or an MCP-connected agent.

### 15.2 Optimistic concurrency

The application should prevent silent overwriting of changes made by another editor.

When an edit is submitted, the server verifies that the record still matches the version on which the edit was based.

If it does not, the update is rejected.

The interface should display the server version and the proposed local version for manual reconciliation.

This behavior should apply equally to MCP operations.

Agents should receive structured conflict information so they can reload and reconcile rather than silently overwriting newer values.

### 15.3 Multi-record transactions

Some logical operations affect more than one record.

Examples include:

- Duplicating and relocating an inventory entry.
- Moving several containers together.
- Reorganizing a cabinet from photographic observations.
- Applying a bulk schema transformation.

Such operations should be committed consistently.

A transaction should not leave a partially updated containment hierarchy if one part fails.

---

## 16. Versioning and History

### 16.1 Versioned inventory

Versioning is a foundational capability rather than a secondary audit feature.

The application should retain an inspectable history of modifications.

Each committed operation should identify:

- The affected records.
- The previous and new state.
- The time of the operation.
- The user or agent responsible.
- An optional description of the change.

The history should support both individual record inspection and larger changes involving many records.

### 16.2 Commits

Groups of related modifications may be represented as commits.

For example:

    Commit 184
    Human user
    Reorganized cabinet MUJI

    Commit 185
    AI agent
    Added technical descriptions to 23 components

    Commit 186
    Human user
    Moved equipment into installation case

This creates a history that resembles a lightweight version-control system.

The precise implementation is open.

### 16.3 Comparison and rollback

Users should be able to compare historical states and understand what changed.

It should be possible to reverse an erroneous operation.

Reverting an earlier change should not unnecessarily destroy valid subsequent modifications.

The design should distinguish selective reversal of a commit from restoring the entire database to an earlier point in time.

### 16.4 Attachments and other data

Versioning should cover more than textual database fields.

Photographs, documents, relationships, and other important inventory information should not be irretrievably overwritten by an ordinary editing operation.

The system should preserve enough historical information to recover from accidental or erroneous edits.

Versioning should be complemented by suitable backup and restoration facilities.

### 16.5 Benefits for agentic interaction

Comprehensive versioning makes broad agent editing practical.

An agent can enrich hundreds of records, reorganize categories, or perform a schema migration as a coherent change.

The user can inspect the resulting commit, compare it with the previous state, and reverse it if necessary.

This enables collaboration between humans and agents without requiring a specialized approval workflow for every individual field.

---

## 17. Data Integrity and Security

Although the system is intended for informal personal inventory management, its underlying structure should remain consistent.

Fundamental constraints include:

- Unique permanent label identities.
- No cycles in physical containment.
- Valid parent-child relationships.
- Consistent coordinate assignments where uniqueness is required.
- Atomic multi-record operations.
- Optimistic concurrency.
- Recoverable historical modifications.

The hosted service should provide appropriate authentication and authorization.

Access permissions may eventually support multiple users or shared inventories.

AI agents should operate through authenticated application interfaces rather than unrestricted database or filesystem access.

Photographs, invoices, serial numbers, and other inventory information may be private.

The system should treat these as user data and avoid unnecessary exposure to third-party services.

Backups and the ability to export the inventory should be considered important operational capabilities.

The inventory should not become permanently dependent on one hosting provider or AI service.

---

## 18. Everyday User Experiences

The application should ultimately make a few fundamental interactions feel natural.

### Finding an object

The user searches for an item by name, description, property, or related concept.

The application displays its inventory record and the chain of containers leading to its expected location.

Where possible, colours, labels, photographs, and coordinates help the user physically locate it.

### Adding an object

The user opens a container, takes a photograph or enters a brief description, and creates an inventory entry.

Additional metadata may be supplied immediately or later.

### Moving an object

The user identifies an inventory entry, supplies the destination container's code or scans its label, and confirms the move.

### Moving a container

The user changes the container's parent and optional coordinates.

All descendants are implicitly relocated.

### Organizing a collection

The user duplicates or creates inventory records, optionally changes quantities and descriptions, and assigns the resulting entries to appropriate containers.

### Photographing a cabinet

The user photographs a collection of labelled drawers.

The application identifies their labels and locations, compares the results with the stored arrangement, and offers to reconcile differences.

### Photographing assorted contents

The user spreads out a group of objects, photographs them, and asks an AI to create or enrich the corresponding inventory records.

### Preparing a kit

The user opens a planned collection and sees which objects are needed and where each is stored.

A packing session can track progress.

### Returning from an activity

The user opens the relevant session and follows a list showing where the collected equipment should be returned.

### Asking an agent

The user asks an AI to find something, identify an object, enrich a collection of records, compare historical versions, or perform a bulk reorganization.

The agent operates through the application's structured interfaces, and its changes appear in the version history.

---

## 19. What the Application Is Not

The project is not intended to become a conventional enterprise inventory or asset-management system by default.

It should not require:

- Detailed purchasing workflows.
- Formal stock accounting.
- Quantity reconciliation for every transaction.
- Asset depreciation.
- Mandatory invoices or prices.
- Mandatory checkout for routine object use.
- Complete technical identification before adding an item.
- Strict category schemas.
- Formal verification of every piece of metadata.
- AI inference for ordinary search and editing.

Some of these capabilities may eventually become useful as optional extensions.

They should not complicate the basic experience unless actual use demonstrates a need.

---

## 20. Development Approach

### 20.1 Build from real experience

The project has already benefited from an empirical experiment with printed labels and a real drawer cabinet.

Further development should continue in that spirit.

Rather than attempting to design every interaction in advance, the application should become usable early enough to expose the difficulties of maintaining a real inventory.

A small but functional system used on actual possessions is more informative than a comprehensive theoretical design.

### 20.2 Initial useful capability

A first usable application would likely involve:

- Hosted inventory storage.
- Container creation and hierarchy navigation.
- Item creation and editing.
- Optional container coordinates.
- Label identifiers and lookup.
- Simple movement operations.
- Photographs.
- Conventional search.
- Basic history.

The exact implementation sequence should remain flexible.

The successful label-recognition software provides a promising component that can be integrated early.

### 20.3 Progressive enrichment

Once ordinary inventory operations work, additional capabilities can be introduced and evaluated.

These may include:

- Photographic cabinet reconciliation.
- AI-assisted item identification.
- MCP integration.
- Custom schemas and page layouts.
- Planned collections and checkout sessions.
- Bulk agent operations.
- More advanced version comparison.
- Live camera overlays.

These are not rigid implementation phases.

Some capabilities may be easier or more useful to develop earlier than expected.

### 20.4 Observe friction

The most useful development feedback will come from ordinary use.

Questions worth asking include:

- How often does a user neglect to record a movement?
- Is it easier to type a four-letter code or scan a label?
- Are photographs sufficiently useful for finding items?
- Does the container hierarchy accurately reflect physical organization?
- Are coordinates worth assigning to particular kinds of containers?
- How often do planned collections help?
- How difficult is resolving concurrent edits?
- Does agent-assisted enrichment measurably improve search?
- Do customized record pages provide enough value to justify their complexity?
- Can live camera overlays become fast and reliable enough for everyday use?

Answers should emerge from experience rather than assumptions.

---

## 21. Open Questions and Possible Evolution

Several details remain deliberately unsettled.

### Container addressing

Two integer coordinates may be sufficient for most drawer cabinets, but other address systems may prove useful.

The application should be adaptable without requiring every storage arrangement to be represented as a regular grid.

### Label recognition

The proof of concept is successful, but further experiments are needed across lighting conditions, orientations, marker sizes, and identifier lengths.

The 100-marker visual-hash approach should remain the baseline unless practical evidence suggests a better alternative.

### Search technology

The initial system can use conventional indexing.

Semantic search, embeddings, or other retrieval methods may eventually improve exploratory discovery, but should be evaluated against the quality of structured metadata and ordinary full-text search.

### Customizable page layouts

The appropriate degree of flexibility remains open.

A small collection of reusable page blocks may be sufficient, or users may eventually benefit from more comprehensive page construction.

### Collections and temporary movements

The exact relationship between planned collections, physical containers, home locations, and packing sessions should be refined through real workflows.

### Real-time computer vision

Live marker tracking and camera overlays are promising but unvalidated.

The initial goal should be useful functionality, not a commitment to a particular augmented-reality technology.

### Multiple users

The application may begin as a personal inventory but could later support households, workshops, teams, or shared equipment collections.

Authentication, history, and concurrency should leave room for that possibility.

### Interoperability

Import, export, backup, scripting, and MCP are important ways to avoid locking users into one interface.

The application should be able to exchange structured inventory data with other tools.

---

## 22. Empirical Foundation

The physical-label system is not merely speculative.

A working prototype has demonstrated that a single ordinary phone photograph can identify 39 labelled drawers, including their letter codes and relative positions, using conventional image processing.

The experiment used:

- Real printed colour labels.
- A custom uppercase font.
- Small `DICT_4X4_100` ArUco markers.
- A deterministic 20,000-label candidate namespace.
- OpenCV-based marker detection.
- Template-based character recognition.
- Colour classification.
- Spatial grouping.

All 39 labels were correctly identified in the full-resolution photograph.

This provides a valuable starting point for the application's photographic interfaces.

The experimental report, `labels-proof-of-concept.md`, and its associated scripts should be retained as project references.

Future experiments and architectural retrospectives should similarly record what was expected, what actually happened, and what was learned.

The purpose of these records is to support informed development, not to freeze the implementation.

---

## 23. Long-Term Vision

The ultimate ambition is a personal system that can answer two related questions:

**Where is the thing I'm looking for?**

And:

**Do I already have something that could solve this problem?**

The first question requires reliable physical organization, labels, container relationships, and search.

The second requires rich knowledge about possessions, photographs, flexible metadata, and the ability to examine and interpret information that may have been collected years earlier.

The system should make it easy to transform an accumulation of poorly documented physical objects into an increasingly useful body of knowledge.

It should be possible to begin with a handful of labelled boxes and only vague descriptions of their contents.

As the user continues to organize, photograph, and use those objects, the inventory becomes progressively more informative.

AI agents can help accelerate that process by recognizing objects, finding relationships, and improving metadata.

The conventional application remains useful without them.

Physical labels provide a bridge from digital information to real-world locations.

Computer vision can interpret that bridge automatically.

Version history makes it possible to experiment freely, correct mistakes, and delegate substantial work to agents.

The resulting application should feel less like operating a warehouse database and more like having a reliable, searchable memory of one's physical possessions.

**The success criterion is not that every object is perfectly catalogued. It is that finding, organizing, and rediscovering things becomes substantially easier than it was before.**

---

*This blueprint records our current understanding of the project and the empirical work completed so far. It is intended to evolve as implementation and real-world use reveal opportunities, limitations, and better approaches.*
